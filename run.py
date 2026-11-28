"""Run locally: python run.py"""
from __future__ import annotations

import uvicorn

if __name__ == '__main__':
    uvicorn.run('app.public:app', host='127.0.0.1', port=6969, reload=False)
