"""
WSGI entry point for render.com (production deployment).
"""
import os
from tcm_app.app import app

if __name__ == '__main__':
    app.run()
