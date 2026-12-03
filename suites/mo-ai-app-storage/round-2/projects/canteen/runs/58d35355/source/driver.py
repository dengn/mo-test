from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.SQLiteDatabase(local) if kind=='reference' else m.SQLiteDatabase.for_dish_catalog(local)
    def write(self,k,v):
        h=self.s.add_dish({'name':k,'category':'main','calories':402.5,'protein':16.25,'price':13.75,'flavor_tags':v,'source':'fixture'})
        return [h,k]
    def read(self,h):
        a=self.s.get_dish_by_id(h[0])
        b=self.s.get_dish_by_name(h[1])
        assert a==b and a['category']=='main' and float(a['protein'])==16.25 and float(a['price'])==13.75 and float(a['calories'])==402.5
        return a['flavor_tags']
