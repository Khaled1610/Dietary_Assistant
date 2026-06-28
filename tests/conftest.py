# tests/conftest.py
# Ensures the dietary_api root is on sys.path so `from app.xxx import ...` works
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
