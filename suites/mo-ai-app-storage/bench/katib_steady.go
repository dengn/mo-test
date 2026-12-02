package main

import (
	"encoding/json"
	"fmt"
	"os"
	"sort"
	"strconv"
	"sync"
	"sync/atomic"
	"time"

	api "github.com/kubeflow/katib/pkg/apis/manager/v1beta1"
	store "github.com/kubeflow/katib/pkg/db/v1beta1/mysql"
)

type Ack struct {
	Trial string
	Value string
}
type Result struct {
	Profile     string
	Clients     int
	Seconds     float64
	Success     int
	Errors      int
	ErrorSample []string
	P50ms       float64
	P95ms       float64
	P99ms       float64
	Writes      []Ack
}

func check(err error) {
	if err != nil {
		panic(err)
	}
}
func sample(id string) *api.ObservationLog {
	return &api.ObservationLog{MetricLogs: []*api.MetricLog{{TimeStamp: "2026-01-01T10:20:02.123456Z", Metric: &api.Metric{Name: "loss", Value: id}}}}
}
func main() {
	db, err := store.NewDBInterface(12 * time.Second)
	check(err)
	db.DBInit()
	check(db.SelectOne())
	profile := os.Args[1]
	width, err := strconv.Atoi(os.Args[2])
	check(err)
	if profile == "init" {
		check(db.RegisterObservationLog("seed", sample("1")))
		return
	}
	var seq atomic.Uint64
	var wg sync.WaitGroup
	var mu sync.Mutex
	start := time.Now()
	until := start.Add(6 * time.Second)
	result := Result{Profile: profile, Clients: width}
	var latency []float64
	for worker := 0; worker < width; worker++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			var localErrors []string
			var localLat []float64
			var writes []Ack
			errors := 0
			for time.Now().Before(until) {
				n := seq.Add(1)
				before := time.Now()
				var problem error
				if profile == "write" || profile == "mixed" && n%5 == 0 {
					value := strconv.FormatUint(n, 10)
					trial := fmt.Sprintf("%s-%d-%d", profile, width, n)
					problem = db.RegisterObservationLog(trial, sample(value))
					if problem == nil {
						writes = append(writes, Ack{trial, value})
					}
				} else {
					data, e := db.GetObservationLog("seed", "loss", "", "")
					problem = e
					if e == nil && (len(data.MetricLogs) != 1 || data.MetricLogs[0].Metric.Value != "1") {
						problem = fmt.Errorf("seed readback mismatch")
					}
				}
				if problem != nil {
					errors++
					if len(localErrors) < 3 {
						localErrors = append(localErrors, problem.Error())
					}
				} else {
					localLat = append(localLat, float64(time.Since(before).Microseconds())/1000)
				}
			}
			mu.Lock()
			defer mu.Unlock()
			result.Errors += errors
			result.Writes = append(result.Writes, writes...)
			latency = append(latency, localLat...)
			for _, e := range localErrors {
				if len(result.ErrorSample) < 5 {
					result.ErrorSample = append(result.ErrorSample, e)
				}
			}
		}()
	}
	wg.Wait()
	result.Seconds = time.Since(start).Seconds()
	result.Success = len(latency)
	sort.Float64s(latency)
	if len(latency) > 0 {
		at := func(p float64) float64 { return latency[int(float64(len(latency)-1)*p)] }
		result.P50ms = at(.50)
		result.P95ms = at(.95)
		result.P99ms = at(.99)
	}
	check(json.NewEncoder(os.Stdout).Encode(result))
}
