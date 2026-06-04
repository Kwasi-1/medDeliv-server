"""
WSGI Entry Point for Production Deployment
Use with gunicorn: gunicorn -w 4 -k eventlet -b 0.0.0.0:5000 wsgi:app
"""
from app import app, socketio

# For gunicorn with eventlet worker
if __name__ == "__main__":
    socketio.run(app)
