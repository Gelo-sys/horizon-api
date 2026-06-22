import os
import json
from datetime import datetime

import pymysql
from flask import Flask, jsonify, request
from flask_cors import CORS
from dotenv import load_dotenv

load_dotenv()

DB_HOST = os.getenv('DB_HOST', 'localhost')
DB_PORT = int(os.getenv('DB_PORT', 3306))
DB_USER = os.getenv('DB_USER', 'root')
DB_PASSWORD = os.getenv('DB_PASSWORD', '')
DB_NAME = os.getenv('DB_NAME', 'horizon_db')
API_KEY = os.getenv('PYTHON_API_KEY', '')
PORT = int(os.getenv('PORT', 5001))

app = Flask(__name__)
CORS(app)


def get_conn():
    return pymysql.connect(
        host=DB_HOST, port=DB_PORT, user=DB_USER,
        password=DB_PASSWORD, database=DB_NAME,
        cursorclass=pymysql.cursors.DictCursor
    )


def check_key():
    return request.headers.get('X-Internal-Key') == API_KEY


def fetch_stats():
    conn = get_conn()
    with conn:
        with conn.cursor() as cur:
            cur.execute('SELECT COUNT(*) AS cnt FROM users')
            total_users = cur.fetchone()['cnt']

            cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE created_at >= NOW() - INTERVAL 30 DAY")
            new_users_30d = cur.fetchone()['cnt']

            cur.execute('SELECT COUNT(*) AS cnt FROM favorites')
            total_favorites = cur.fetchone()['cnt']

            cur.execute('SELECT COUNT(*) AS cnt FROM compare_history')
            total_history = cur.fetchone()['cnt']

            cur.execute("""
                SELECT DATE(created_at) AS date, COUNT(*) AS count
                FROM users
                WHERE created_at >= NOW() - INTERVAL 30 DAY
                GROUP BY DATE(created_at)
                ORDER BY date
            """)
            signups_raw = cur.fetchall()
            signups = [{'date': str(r['date']), 'count': r['count']} for r in signups_raw]

            cur.execute('SELECT item1, item2 FROM compare_history')
            rows = cur.fetchall()

    platform_counts = {}
    for r in rows:
        for col in ('item1', 'item2'):
            item = r[col] if isinstance(r[col], dict) else json.loads(r[col])
            p = item.get('platform', 'other')
            platform_counts[p] = platform_counts.get(p, 0) + 1
    platforms = [{'platform': k, 'count': v} for k, v in sorted(platform_counts.items(), key=lambda x: -x[1])]

    return {
        'users': total_users,
        'new_users_30d': new_users_30d,
        'favorites': total_favorites,
        'history': total_history,
        'signups': signups,
        'platforms': platforms,
        'generated_at': datetime.utcnow().isoformat() + 'Z'
    }


def fetch_users():
    conn = get_conn()
    with conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT u.id, u.name, u.email, u.picture, u.created_at,
                       COUNT(DISTINCT f.id) AS favorites_count,
                       COUNT(DISTINCT h.id) AS history_count
                FROM users u
                LEFT JOIN favorites f ON f.user_id = u.id
                LEFT JOIN compare_history h ON h.user_id = u.id
                GROUP BY u.id
                ORDER BY u.created_at DESC
            """)
            rows = cur.fetchall()
    return [{
        'id': r['id'], 'name': r['name'], 'email': r['email'],
        'picture': r['picture'], 'created_at': str(r['created_at']),
        'favorites_count': r['favorites_count'],
        'history_count': r['history_count']
    } for r in rows]


def fetch_user_stats(user_id):
    conn = get_conn()
    with conn:
        with conn.cursor() as cur:
            cur.execute('SELECT COUNT(*) AS cnt FROM favorites WHERE user_id=%s', (user_id,))
            fav_count = cur.fetchone()['cnt']

            cur.execute('SELECT COUNT(*) AS cnt FROM compare_history WHERE user_id=%s', (user_id,))
            hist_count = cur.fetchone()['cnt']

            cur.execute('SELECT item1, item2 FROM compare_history WHERE user_id=%s', (user_id,))
            rows = cur.fetchall()
            platform_counts = {}
            for r in rows:
                for col in ('item1', 'item2'):
                    item = r[col] if isinstance(r[col], dict) else json.loads(r[col])
                    p = item.get('platform', 'other')
                    platform_counts[p] = platform_counts.get(p, 0) + 1
            platforms = [{'platform': k, 'count': v} for k, v in sorted(platform_counts.items(), key=lambda x: -x[1])]

            cur.execute("""
                SELECT DATE(compared_at) AS date, COUNT(*) AS count
                FROM compare_history
                WHERE user_id=%s AND compared_at >= NOW() - INTERVAL 30 DAY
                GROUP BY DATE(compared_at)
                ORDER BY date
            """, (user_id,))
            activity = [{'date': str(r['date']), 'count': r['count']} for r in cur.fetchall()]

    return {
        'favorites': fav_count,
        'comparisons': hist_count,
        'platforms': platforms,
        'activity': activity,
        'generated_at': datetime.utcnow().isoformat() + 'Z'
    }


@app.route('/stats')
def stats():
    if not check_key():
        return jsonify({'error': 'Unauthorized'}), 401
    try:
        return jsonify(fetch_stats())
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/users')
def users():
    if not check_key():
        return jsonify({'error': 'Unauthorized'}), 401
    try:
        return jsonify(fetch_users())
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/user/<int:user_id>/stats')
def user_stats(user_id):
    if not check_key():
        return jsonify({'error': 'Unauthorized'}), 401
    try:
        return jsonify(fetch_user_stats(user_id))
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/health')
def health():
    return jsonify({'ok': True})


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=PORT, debug=False)
