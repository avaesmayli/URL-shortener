import psycopg2
from psycopg2.extras import RealDictCursor
from flask import Flask, redirect, render_template, request, jsonify
from datetime import datetime
from psycopg2.extras import DictCursor



DB_CONFIG = {
    "dbname": "db_final_project",
    "user": "avaesmayli",
    "password": "Awa465164#",
    "host": "localhost",
    "port": 5432
}

def get_db_connection():
    try:
        conn = psycopg2.connect(**DB_CONFIG, cursor_factory=RealDictCursor)
        print("Connect successfully")
        return conn
    except Exception as e:
        print("Database connection failed:", e)
        return None


def create_tables():

    create_table_query = """
    CREATE TABLE IF NOT EXISTS links (
        id SERIAL PRIMARY KEY,
        original_url TEXT NOT NULL,
        short_url VARCHAR(6) UNIQUE NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        expires_at TIMESTAMP,
        click_count INTEGER DEFAULT 0
    );
    """

  
    drop_trigger_query = "DROP TRIGGER IF EXISTS link_expiry_trigger ON links;"
    drop_function_query = "DROP FUNCTION IF EXISTS check_link_expiry;"

    create_function_generate_short_url_query = """
    CREATE OR REPLACE FUNCTION generate_short_url()
    RETURNS VARCHAR(6) AS $$
    DECLARE
        characters VARCHAR(37) := 'abcdefghijklmnopqrstuvwxyz0123456789';
        short_url VARCHAR(6);
    BEGIN
        short_url := '';
        FOR i IN 1..6 LOOP
            short_url := short_url || substr(characters, floor(random() * 36 + 1)::int, 1);
        END LOOP;
        RETURN short_url;
    END;
    $$ LANGUAGE plpgsql;
    """

    
    create_function_query = """
    CREATE OR REPLACE FUNCTION save_link(original_url TEXT)
    RETURNS VARCHAR(6) AS $$
    DECLARE
        short_url VARCHAR(6);
        expiration_time TIMESTAMP;
    BEGIN
        short_url := generate_short_url();
        expiration_time := CURRENT_TIMESTAMP + INTERVAL '7 days';
        
        INSERT INTO links (original_url, short_url, expires_at)
        VALUES (original_url, short_url, expiration_time);
        
        RETURN short_url; 
    END;
    $$ LANGUAGE plpgsql;
    """
    
    
    create_trigger_query = """
    CREATE OR REPLACE FUNCTION check_link_expiry() 
    RETURNS TRIGGER AS $$
    BEGIN
        IF NEW.expires_at < CURRENT_TIMESTAMP THEN
            DELETE FROM links WHERE id = NEW.id;
        END IF;
        RETURN NEW;
    END;
    $$ LANGUAGE plpgsql;

    CREATE TRIGGER link_expiry_trigger
    BEFORE INSERT ON links
    FOR EACH ROW
    EXECUTE FUNCTION check_link_expiry();
    """

    conn = get_db_connection()
    if conn:
        try:
            with conn.cursor() as cur:
                
                cur.execute(drop_trigger_query)
                cur.execute(drop_function_query)
                
                cur.execute(create_table_query)
                cur.execute(create_function_generate_short_url_query)
                cur.execute(create_function_query)
                cur.execute(create_trigger_query)
                conn.commit()
            print("Tables, function and trigger created successfully.")
        except Exception as e:
            print("Error creating tables, function, or trigger:", e)
        finally:
            conn.close()


create_tables()


def save_link(original_url):
    conn = get_db_connection()
    if conn:
        try:
            with conn.cursor() as cur:
                
                cur.execute("SELECT short_url FROM links WHERE original_url = %s;", (original_url,))
                existing_short_url = cur.fetchone()

                if existing_short_url:
                    return existing_short_url['short_url']
                else:
                    cur.execute("SELECT save_link(%s);", (original_url,))
                    short_url = cur.fetchone()['save_link']  
                    conn.commit()
                    return short_url 
        except Exception as e:
            print("Error saving link:", e)
            return None
        finally:
            conn.close()


def get_original_url(short_url):
    conn = get_db_connection()
    if conn:
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT original_url FROM links WHERE short_url = %s;", (short_url,))
                result = cur.fetchone()

                if result:
                    return result['original_url']
                else:
                    return None
        except Exception as e:
            print("Error retrieving original URL:", e)
            return None
        finally:
            conn.close()

app = Flask(__name__)

@app.route('/shorten', methods=['POST'])
def shorten_url():
    data = request.json
    original_url = data.get('url')
    
    if not original_url:
        return jsonify({"error": "URL is required"}), 400

    short_url = save_link(original_url)
    if short_url:
        return jsonify({"short_url": short_url}), 201
    return jsonify({"error": "Failed to shorten URL"}), 500


@app.route('/expand', methods=['POST'])
def expand_url():
    data = request.json  
    short_url = data.get('short_url')

    if not short_url:
        return jsonify({"error": "short_url is required"}), 400

    original_url = get_original_url(short_url)

    if original_url:
        return jsonify({"original_url": original_url}), 200
    else:
        return jsonify({"error": "Short URL not found"}), 404


@app.route('/<short_url>')
def redirect_to_url(short_url):
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=DictCursor)

    cursor.execute('SELECT original_url, click_count, expires_at FROM links WHERE short_url = %s', (short_url,))
    url_data = cursor.fetchone()

    if url_data is None:
        cursor.close()
        conn.close()
        return 'URL not found', 404

    if datetime.now() > url_data['expires_at']:
        cursor.execute('DELETE FROM links WHERE short_url = %s', (short_url,))
        conn.commit()
        cursor.close()
        conn.close()
        return 'URL has expired', 410

    cursor.execute('UPDATE links SET click_count = click_count + 1 WHERE short_url = %s', (short_url,))
    conn.commit()
    cursor.close()
    conn.close()

    return redirect(url_data['original_url'])

@app.route('/dashboard')
def dashboard():
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=DictCursor)

    cursor.execute('''SELECT DATE(created_at) as date, COUNT(*) as total_links
                      FROM links
                      GROUP BY DATE(created_at)''')
    daily_links = cursor.fetchall()

    cursor.execute('''SELECT short_url, original_url, click_count
                      FROM links
                      ORDER BY click_count DESC
                      LIMIT 3''')
    top_links = cursor.fetchall()

    cursor.execute('''SELECT short_url, original_url, expires_at, click_count
                      FROM links''')
    all_links = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template('dashboard.html', daily_links=daily_links, top_links=top_links, all_links=all_links)



if __name__ == '__main__':
    app.run(debug=True)