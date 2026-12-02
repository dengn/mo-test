// Copyright 2026 The OpenAgent Authors. All Rights Reserved.
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//      http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

package storefavorite

import "xorm.io/xorm"

// StoreFavorite records that a user has starred or watched a store (agent).
// One row per (user, type, target store). Star and Watch share this table,
// distinguished by Type.
type StoreFavorite struct {
	Owner       string `xorm:"varchar(100) notnull pk" json:"owner"`
	Name        string `xorm:"varchar(100) notnull pk" json:"name"`
	CreatedTime string `xorm:"varchar(100)" json:"createdTime"`

	Type       string `xorm:"varchar(20) index(idx_favorite)" json:"type"`
	StoreOwner string `xorm:"varchar(100) index(idx_favorite)" json:"storeOwner"`
	StoreName  string `xorm:"varchar(100) index(idx_favorite)" json:"storeName"`
}

func Get(engine *xorm.Engine, user, favoriteType, storeOwner, storeName string) (*StoreFavorite, error) {
	favorite := StoreFavorite{Owner: user, Type: favoriteType, StoreOwner: storeOwner, StoreName: storeName}
	existed, err := engine.Get(&favorite)
	if err != nil {
		return nil, err
	}
	if !existed {
		return nil, nil
	}
	return &favorite, nil
}

func Toggle(engine *xorm.Engine, user, favoriteType, storeOwner, storeName string, newName, createdTime func() string) (bool, error) {
	existing, err := Get(engine, user, favoriteType, storeOwner, storeName)
	if err != nil {
		return false, err
	}

	if existing != nil {
		_, err = engine.Where("owner = ? and type = ? and store_owner = ? and store_name = ?", user, favoriteType, storeOwner, storeName).Delete(&StoreFavorite{})
		if err != nil {
			return false, err
		}
		return false, nil
	}

	favorite := &StoreFavorite{
		Owner:       user,
		Name:        newName(),
		CreatedTime: createdTime(),
		Type:        favoriteType,
		StoreOwner:  storeOwner,
		StoreName:   storeName,
	}
	_, err = engine.Insert(favorite)
	if err != nil {
		return false, err
	}
	return true, nil
}
