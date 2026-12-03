import os
from sqlalchemy import create_engine

engine = create_engine(os.getenv("X50_URL", "sqlite:///posts.db"))
