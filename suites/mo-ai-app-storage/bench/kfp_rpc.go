package main

import (
	"database/sql"
	"fmt"
	_ "github.com/go-sql-driver/mysql"
	"github.com/kubeflow/pipelines/backend/src/apiserver/common/sql/dialect"
	"github.com/kubeflow/pipelines/backend/src/apiserver/model"
	"github.com/kubeflow/pipelines/backend/src/apiserver/storage"
	"github.com/kubeflow/pipelines/backend/src/common/util"
	"os"
)

func main() {
	var db *sql.DB
	var d dialect.DBDialect
	var err error
	if os.Getenv("BENCH_INIT") == "1" {
		db, d, err = storage.NewFakeDB()
	} else {
		db, err = sql.Open("mysql", os.Getenv("KFP_MATRIXONE_EXPERIMENT_TEST_DSN"))
		d = dialect.NewDBDialect("mysql")
	}
	if err != nil {
		panic(err)
	}
	defer db.Close()
	repo, err := storage.NewExperimentStore(db, util.NewRealTime(), util.NewUUIDGenerator(), d)
	if err != nil {
		panic(err)
	}
	serve(func(kind string, i int) error {
		name := fmt.Sprintf("experiment-%d", i)
		description := fmt.Sprintf("本地训练 %d", i)
		if kind == "write" {
			_, err := repo.CreateExperiment(&model.Experiment{Name: name, Namespace: "local", Description: description})
			return err
		}
		row, err := repo.GetExperimentByNameNamespace(name, "local")
		if err == nil && (row == nil || row.Description != description || row.Name != name) {
			return fmt.Errorf("missing experiment %s", name)
		}
		return err
	})
}
