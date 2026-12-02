package main

import (
	"encoding/json"
	"fmt"
	"os"
	"time"

	api "github.com/kubeflow/katib/pkg/apis/manager/v1beta1"
	store "github.com/kubeflow/katib/pkg/db/v1beta1/mysql"
)

func check(err error) {
	if err != nil {
		panic(err)
	}
}
func main() {
	db, err := store.NewDBInterface(12 * time.Second)
	check(err)
	db.DBInit()
	check(db.SelectOne())
	var data []map[string]string
	stamp := func(i int) string { return fmt.Sprintf("2026-01-01T10:20:%02d.123456Z", i) }
	if os.Args[1] == "warm" {
		for g := 0; g < 3; g++ {
			var log api.ObservationLog
			for i := 0; i < 12; i++ {
				log.MetricLogs = append(log.MetricLogs, &api.MetricLog{TimeStamp: stamp(i), Metric: &api.Metric{Name: "loss", Value: fmt.Sprintf("%d.%d", g, i)}})
			}
			check(db.RegisterObservationLog(fmt.Sprintf("trial-%d", g), &log))
		}
		check(db.DeleteObservationLog("trial-2"))
	}
	for g := 0; g < 3; g++ {
		rows, err := db.GetObservationLog(fmt.Sprintf("trial-%d", g), "loss", stamp(2), stamp(8))
		check(err)
		count := 7
		if g == 2 {
			count = 0
		}
		if len(rows.MetricLogs) != count {
			panic(fmt.Sprintf("got %d metric rows for trial %d, expected %d", len(rows.MetricLogs), g, count))
		}
		for j, m := range rows.MetricLogs {
			expected := fmt.Sprintf("%d.%d", g, j+2)
			t, err := time.Parse(time.RFC3339Nano, m.TimeStamp)
			check(err)
			if m.Metric.Name != "loss" || m.Metric.Value != expected || t.Format(time.RFC3339Nano) != stamp(j+2) {
				panic(m)
			}
			data = append(data, map[string]string{"trial": fmt.Sprint(g), "timestamp": m.TimeStamp, "value": m.Metric.Value})
		}
	}
	check(json.NewEncoder(os.Stdout).Encode(data))
}
