# PG Management System (Flask + MySQL)

## Requirements
- Python 3.x
- Flask
- MySQL
- pip install -r requirements.txt

## Setup Instructions
1. Create a virtual environment
2. Install requirements:
   pip install -r requirements.txt

3. Import the database:
   mysql -u root -p
   CREATE DATABASE pg_db;
   USE pg_db;
   SOURCE db_backup.sql;

4. Run the app:
   python app.py

App will run on http://localhost:5000
