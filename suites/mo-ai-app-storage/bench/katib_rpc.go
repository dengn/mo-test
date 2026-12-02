package main

import (
	"fmt"
	api "github.com/kubeflow/katib/pkg/apis/manager/v1beta1"
	store "github.com/kubeflow/katib/pkg/db/v1beta1/mysql"
	"time"
)

func main() {
	db, err := store.NewDBInterface(12 * time.Second)
	if err != nil {
		panic(err)
	}
	db.DBInit()
	if err = db.SelectOne(); err != nil {
		panic(err)
	}
	serve(func(kind string, i int) error {
		trial := fmt.Sprintf("synthetic-%d", i)
		value := fmt.Sprintf("%d", i)
		if kind == "write" {
			return db.RegisterObservationLog(trial, &api.ObservationLog{MetricLogs: []*api.MetricLog{{TimeStamp: "2026-01-01T10:20:02.123456Z", Metric: &api.Metric{Name: "loss", Value: value}}}})
		}
		row, err := db.GetObservationLog(trial, "loss", "", "")
		if err == nil && (len(row.MetricLogs) != 1 || row.MetricLogs[0].Metric.Value != value) {
			return fmt.Errorf("metric mismatch %s", trial)
		}
		return err
	})
}
