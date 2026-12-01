import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from app import create_app  # noqa: E402

app = create_app()

if __name__ == '__main__':
    debug_mode = os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    app.run(debug=debug_mode)
