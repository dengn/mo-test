package dao

import (
	"context"
	"encoding/json"
	"fmt"
	"gorm.io/gorm"
	"os"
	"ragflow/internal/entity"
	"testing"
	"time"
)

func TestMatrixOneApplicationWorker(t *testing.T) {
	db, err := gorm.Open(newMigrationAwareDialector(os.Getenv("RAGFLOW_WORKLOAD_DSN")), &gorm.Config{TranslateError: true})
	if err != nil {
		t.Fatal(err)
	}
	sqlDB, err := db.DB()
	if err != nil {
		t.Fatal(err)
	}
	defer sqlDB.Close()
	if os.Getenv("BENCH_INIT") == "1" {
		if err = db.AutoMigrate(&entity.API4Conversation{}, &entity.API4ConversationMessage{}, &entity.API4ConversationReference{}, &entity.ChatSession{}, &entity.ConversationMessage{}, &entity.ConversationReference{}); err != nil {
			t.Fatal(err)
		}
	}
	dao := NewChatSessionDAO()
	serve(func(kind string, i int) error {
		key := fmt.Sprintf("chat-%d", i)
		name := fmt.Sprintf("会话 %d", i)
		if kind == "write" {
			stamp := time.Now()
			ms := stamp.UnixMilli()
			return dao.Create(context.Background(), db, &entity.ChatSession{ID: key, DialogID: "local", Name: &name, Message: json.RawMessage(`[{"role":"assistant","content":"summary"}]`), BaseModel: entity.BaseModel{CreateTime: &ms, CreateDate: &stamp, UpdateTime: &ms, UpdateDate: &stamp}})
		}
		row, err := dao.GetByID(context.Background(), db, key)
		if err == nil && (row == nil || row.Name == nil || *row.Name != name || row.DialogID != "local") {
			return fmt.Errorf("conversation mismatch %s", key)
		}
		return err
	})
}
