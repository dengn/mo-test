from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.GoalStore(Path(local))
    def write(self,k,v):
        g=self.s.create_goal(k,v,source='user',priority='high')
        t=self.s.add_task(g.id,'review',3)
        return [g.id,t.id,k]
    def read(self,h):
        goal=self.s.get_goal(h[0])
        t,=goal.tasks
        assert goal.title==h[2] and goal.priority=='high' and goal.status=='queued' and goal.source=='user'
        assert t.id==h[1] and t.description=='review' and t.order_index==3 and t.goal_id==goal.id
        return goal.description
