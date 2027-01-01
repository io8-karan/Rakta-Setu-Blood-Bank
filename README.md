# Rakta Setu — Blood Bank Management System

A Flask-based blood bank management project with HTML, CSS, JavaScript templates and a MySQL backend.

## Requirements
- Python 3.10+
- MySQL
- Packages listed in `requirements.txt`

## Run locally
1. Create and activate a virtual environment.
2. Install dependencies: `pip install -r requirements.txt`
3. Create a local `.env` file using `.env.example` and fill in your own API keys.
4. Configure the MySQL database settings in `app.py` for your local database.
5. Run `python app.py` and open `http://127.0.0.1:5000`.

## Environment and security
- Do not commit `.env` or API keys.
- Set a strong `FLASK_SECRET_KEY` in your deployment environment.
- Change/remove the sample login credentials before exposing the app publicly.
- Configure a production MySQL database and update the database connection settings before deployment.
- Do not use Flask's development server for production.
