from flask import Flask, jsonify, request, send_from_directory, Response
from flask_cors import CORS
import uuid
from datetime import datetime, timedelta
from io import BytesIO
import pandas as pd
import config

app = Flask(__name__, static_folder='.', static_url_path='')
CORS(app)

# Import database module based on configuration
DB_ENGINE = None
text = None

if config.DB_TYPE == 'mysql':
    try:
        from sqlalchemy import create_engine, text
        import pymysql  # type: ignore
        pymysql.install_as_MySQLdb()
        DB_ENGINE = create_engine(
            f"mysql+pymysql://{config.MYSQL_USER}:{config.MYSQL_PASSWORD}@{config.MYSQL_HOST}:{config.MYSQL_PORT}/{config.MYSQL_DATABASE}",
            pool_pre_ping=True
        )
        print(f"Connected to MySQL database: {config.MYSQL_DATABASE}")
    except ImportError as e:
        print("PyMySQL or SQLAlchemy not installed. Install with: pip install pymysql sqlalchemy")
        raise
elif config.DB_TYPE == 'postgresql':
    try:
        from sqlalchemy import create_engine, text
        import psycopg2  # type: ignore
        DB_ENGINE = create_engine(
            f"postgresql://{config.POSTGRES_USER}:{config.POSTGRES_PASSWORD}@{config.POSTGRES_HOST}:{config.POSTGRES_PORT}/{config.POSTGRES_DATABASE}",
            pool_pre_ping=True
        )
        print(f"Connected to PostgreSQL database: {config.POSTGRES_DATABASE}")
    except ImportError as e:
        print("psycopg2 or SQLAlchemy not installed. Install with: pip install psycopg2-binary sqlalchemy")
        raise
else:
    # SQLite (default) - no SQLAlchemy needed
    import sqlite3
    print(f"Using SQLite database: {config.SQLITE_DB_PATH}")

def get_db_connection():
    """Create and return a database connection."""
    if config.DB_TYPE == 'sqlite':
        conn = sqlite3.connect(config.SQLITE_DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn
    else:
        # SQLAlchemy connection for MySQL/PostgreSQL
        return DB_ENGINE.connect()

def execute_query(query, params=None, fetch=False, fetch_one=False):
    """Execute a SQL query and return results."""
    if config.DB_TYPE == 'sqlite':
        conn = get_db_connection()
        cursor = conn.cursor()
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)
        
        if fetch_one:
            result = cursor.fetchone()
            conn.commit()
            conn.close()
            return dict(result) if result else None
        elif fetch:
            results = cursor.fetchall()
            conn.commit()
            conn.close()
            return [dict(row) for row in results]
        else:
            conn.commit()
            rowcount = cursor.rowcount
            conn.close()
            return rowcount
    else:
        # SQLAlchemy for MySQL/PostgreSQL
        # Convert ? placeholders to :param format for SQLAlchemy
        if params and isinstance(params, tuple):
            # Convert ? to :param_0, :param_1, etc.
            query_named = query
            param_dict = {}
            for i, param in enumerate(params):
                param_name = f'param_{i}'
                query_named = query_named.replace('?', f':{param_name}', 1)
                param_dict[param_name] = param
            params = param_dict
        
        conn = get_db_connection()
        try:
            if params:
                result = conn.execute(text(query_named if isinstance(params, dict) else query), params if isinstance(params, dict) else {})
            else:
                result = conn.execute(text(query))
            
            if fetch_one:
                row = result.fetchone()
                conn.commit()
                conn.close()
                return dict(row._mapping) if row else None
            elif fetch:
                rows = result.fetchall()
                conn.commit()
                conn.close()
                return [dict(row._mapping) for row in rows]
            else:
                conn.commit()
                rowcount = result.rowcount
                conn.close()
                return rowcount
        except Exception as e:
            conn.rollback()
            conn.close()
            raise e

def init_database():
    """Initialize the database with tables and demo data if needed."""
    # Create Events table
    execute_query('''
        CREATE TABLE IF NOT EXISTS events (
            event_id VARCHAR(255) PRIMARY KEY,
            title VARCHAR(255) NOT NULL,
            start_time VARCHAR(255) NOT NULL,
            end_time VARCHAR(255) NOT NULL,
            description TEXT
        )
    ''')
    
    # Create Resources table
    execute_query('''
        CREATE TABLE IF NOT EXISTS resources (
            resource_id VARCHAR(255) PRIMARY KEY,
            resource_name VARCHAR(255) NOT NULL,
            resource_type VARCHAR(255) NOT NULL
        )
    ''')
    
    # Create Allocations table
    execute_query('''
        CREATE TABLE IF NOT EXISTS allocations (
            allocation_id VARCHAR(255) PRIMARY KEY,
            event_id VARCHAR(255) NOT NULL,
            resource_id VARCHAR(255) NOT NULL,
            FOREIGN KEY (event_id) REFERENCES events(event_id) ON DELETE CASCADE,
            FOREIGN KEY (resource_id) REFERENCES resources(resource_id) ON DELETE CASCADE
        )
    ''')
    
    # Database initialized - no demo data seeded
    print('Database tables created successfully')

# Initialize database on startup
init_database()

# ========== EVENTS API ==========

@app.route('/api/events', methods=['GET'])
def get_all_events():
    """Get all events."""
    events = execute_query('SELECT * FROM events ORDER BY start_time ASC', fetch=True)
    return jsonify(events)

@app.route('/api/events/<event_id>', methods=['GET'])
def get_event(event_id):
    """Get event by ID."""
    event = execute_query('SELECT * FROM events WHERE event_id = ?', (event_id,), fetch_one=True)
    
    if event is None:
        return jsonify({'error': 'Event not found'}), 404
    
    return jsonify(event)

@app.route('/api/events', methods=['POST'])
def create_or_update_event():
    """Create or update an event."""
    data = request.get_json()
    
    if not data or not data.get('title') or not data.get('start_time') or not data.get('end_time'):
        return jsonify({'error': 'Title, start_time, and end_time are required'}), 400
    
    if data.get('event_id'):
        # Update existing event
        execute_query('''
            UPDATE events 
            SET title = ?, start_time = ?, end_time = ?, description = ? 
            WHERE event_id = ?
        ''', (data['title'], data['start_time'], data['end_time'], 
              data.get('description', ''), data['event_id']))
        event_id = data['event_id']
    else:
        # Create new event
        event_id = str(uuid.uuid4())
        execute_query('''
            INSERT INTO events (event_id, title, start_time, end_time, description)
            VALUES (?, ?, ?, ?, ?)
        ''', (event_id, data['title'], data['start_time'], data['end_time'], 
              data.get('description', '')))
    
    # If requested_resources provided, validate and attempt to allocate them
    allocation_results = {
        'allocated': [],
        'unavailable': [],
        'conflicts': []
    }

    requested = data.get('requested_resources') or []
    if isinstance(requested, list) and requested:
        # For updates we want to replace allocations only after validation
        # First, perform validation for each requested resource
        for resource_id in requested:
            # Check resource exists
            resource = execute_query('SELECT * FROM resources WHERE resource_id = ?', (resource_id,), fetch_one=True)
            if resource is None:
                allocation_results['unavailable'].append({'resource_id': resource_id, 'reason': 'not_found'})
                continue

            # Check for conflicting allocations on this resource
            # Find allocations for this resource that belong to other events
            params = (resource_id,)
            allocs = execute_query('SELECT * FROM allocations WHERE resource_id = ?', params, fetch=True)

            conflict_found = False
            for alloc in allocs:
                if alloc['event_id'] == event_id:
                    # skip self (for updates)
                    continue

                other_event = execute_query('SELECT * FROM events WHERE event_id = ?', (alloc['event_id'],), fetch_one=True)
                if not other_event:
                    continue

                # Time overlap check
                try:
                    check_start = datetime.fromisoformat(data['start_time'])
                    check_end = datetime.fromisoformat(data['end_time'])
                    other_start = datetime.fromisoformat(other_event['start_time'])
                    other_end = datetime.fromisoformat(other_event['end_time'])
                except Exception:
                    # If parsing fails, mark as conflict to be safe
                    allocation_results['conflicts'].append({'resource_id': resource_id, 'conflicting_event': other_event})
                    conflict_found = True
                    break

                if check_start < other_end and other_start < check_end:
                    allocation_results['conflicts'].append({'resource_id': resource_id, 'conflicting_event': other_event})
                    conflict_found = True
                    break

            if not conflict_found:
                # allocate
                execute_query(
                    'INSERT INTO allocations (allocation_id, event_id, resource_id) VALUES (?, ?, ?)',
                    (str(uuid.uuid4()), event_id, resource_id)
                )
                allocation_results['allocated'].append(resource_id)
        
    # Return event details and allocation result summary
    return jsonify({
        'event_id': event_id,
        'title': data['title'],
        'start_time': data['start_time'],
        'end_time': data['end_time'],
        'description': data.get('description', ''),
        'allocations': allocation_results
    })

@app.route('/api/events/<event_id>', methods=['DELETE'])
def delete_event(event_id):
    """Delete an event."""
    rowcount = execute_query('DELETE FROM events WHERE event_id = ?', (event_id,))
    
    if rowcount == 0:
        return jsonify({'error': 'Event not found'}), 404
    
    return jsonify({'message': 'Event deleted successfully'})

# ========== RESOURCES API ==========

@app.route('/api/resources', methods=['GET'])
def get_all_resources():
    """Get all resources, with "is_allocated" flag for resources used by upcoming events.
    A resource is considered allocated if there exists an allocation pointing to an event
    whose `end_time` is in the future (relative to the server's current time).
    """
    resources = execute_query('SELECT * FROM resources ORDER BY resource_name ASC', fetch=True)

    # If no resources, return early
    if not resources:
        return jsonify([])

    enriched = []
    now_iso = datetime.now().isoformat(timespec='minutes')

    for r in resources:
        # Count allocations that reference events ending in the future
        cnt_row = execute_query(
            'SELECT COUNT(*) as cnt FROM allocations a JOIN events e ON a.event_id = e.event_id WHERE a.resource_id = ? AND e.end_time > ?',
            (r['resource_id'], now_iso),
            fetch_one=True
        )
        allocated = False
        try:
            allocated = int(cnt_row['cnt']) > 0
        except Exception:
            # Fallback: treat as not allocated
            allocated = False

        r_copy = dict(r)
        r_copy['is_allocated'] = allocated
        enriched.append(r_copy)

    return jsonify(enriched)

@app.route('/api/resources/<resource_id>', methods=['GET'])
def get_resource(resource_id):
    """Get resource by ID."""
    resource = execute_query('SELECT * FROM resources WHERE resource_id = ?', (resource_id,), fetch_one=True)
    
    if resource is None:
        return jsonify({'error': 'Resource not found'}), 404
    
    return jsonify(resource)

@app.route('/api/resources', methods=['POST'])
def create_or_update_resource():
    """Create or update a resource."""
    data = request.get_json()
    
    if not data or not data.get('resource_name') or not data.get('resource_type'):
        return jsonify({'error': 'Resource name and type are required'}), 400
    
    if data.get('resource_id'):
        # Update existing resource
        execute_query('''
            UPDATE resources 
            SET resource_name = ?, resource_type = ? 
            WHERE resource_id = ?
        ''', (data['resource_name'], data['resource_type'], data['resource_id']))
        resource_id = data['resource_id']
    else:
        # Create new resource
        resource_id = str(uuid.uuid4())
        execute_query('''
            INSERT INTO resources (resource_id, resource_name, resource_type)
            VALUES (?, ?, ?)
        ''', (resource_id, data['resource_name'], data['resource_type']))
    
    return jsonify({
        'resource_id': resource_id,
        'resource_name': data['resource_name'],
        'resource_type': data['resource_type']
    })

@app.route('/api/resources/<resource_id>', methods=['DELETE'])
def delete_resource(resource_id):
    """Delete a resource."""
    rowcount = execute_query('DELETE FROM resources WHERE resource_id = ?', (resource_id,))
    
    if rowcount == 0:
        return jsonify({'error': 'Resource not found'}), 404
    
    return jsonify({'message': 'Resource deleted successfully'})

# ========== ALLOCATIONS API ==========

@app.route('/api/allocations/event/<event_id>', methods=['GET'])
def get_event_allocations(event_id):
    """Get allocations for an event."""
    allocations = execute_query('SELECT * FROM allocations WHERE event_id = ?', (event_id,), fetch=True)
    return jsonify(allocations)

@app.route('/api/allocations/resource/<resource_id>', methods=['GET'])
def get_resource_allocations(resource_id):
    """Get allocations for a resource."""
    allocations = execute_query('SELECT * FROM allocations WHERE resource_id = ?', (resource_id,), fetch=True)
    return jsonify(allocations)

@app.route('/api/allocations/event/<event_id>', methods=['POST'])
def set_event_allocations(event_id):
    """Set allocations for an event (replaces all existing allocations)."""
    data = request.get_json()
    resource_ids = data.get('resourceIds', [])
    
    if not isinstance(resource_ids, list):
        return jsonify({'error': 'resourceIds must be an array'}), 400
    
    # Delete existing allocations
    execute_query('DELETE FROM allocations WHERE event_id = ?', (event_id,))
    
    # Insert new allocations
    if resource_ids:
        for resource_id in resource_ids:
            execute_query(
                'INSERT INTO allocations (allocation_id, event_id, resource_id) VALUES (?, ?, ?)',
                (str(uuid.uuid4()), event_id, resource_id)
            )
    
    return jsonify({
        'message': 'Allocations updated successfully',
        'count': len(resource_ids)
    })

# ========== EXCEL EXPORT API ==========

@app.route('/api/export/excel', methods=['GET'])
def export_to_excel():
    """Export all data to Excel format."""
    try:
        # Get all data
        events = execute_query('SELECT * FROM events ORDER BY start_time ASC', fetch=True)
        resources = execute_query('SELECT * FROM resources ORDER BY resource_name ASC', fetch=True)
        allocations = execute_query('SELECT * FROM allocations', fetch=True)
        
        # Create Excel writer
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            # Events sheet
            if events:
                events_df = pd.DataFrame(events)
                events_df.to_excel(writer, sheet_name='Events', index=False)
            else:
                pd.DataFrame(columns=['event_id', 'title', 'start_time', 'end_time', 'description']).to_excel(
                    writer, sheet_name='Events', index=False
                )
            
            # Resources sheet
            if resources:
                resources_df = pd.DataFrame(resources)
                resources_df.to_excel(writer, sheet_name='Resources', index=False)
            else:
                pd.DataFrame(columns=['resource_id', 'resource_name', 'resource_type']).to_excel(
                    writer, sheet_name='Resources', index=False
                )
            
            # Allocations sheet with joined data
            if allocations:
                # Join allocations with events and resources for better readability
                allocations_list = []
                for alloc in allocations:
                    event = execute_query('SELECT title FROM events WHERE event_id = ?', (alloc['event_id'],), fetch_one=True)
                    resource = execute_query('SELECT resource_name, resource_type FROM resources WHERE resource_id = ?', (alloc['resource_id'],), fetch_one=True)
                    allocations_list.append({
                        'allocation_id': alloc['allocation_id'],
                        'event_id': alloc['event_id'],
                        'event_title': event['title'] if event else 'N/A',
                        'resource_id': alloc['resource_id'],
                        'resource_name': resource['resource_name'] if resource else 'N/A',
                        'resource_type': resource['resource_type'] if resource else 'N/A'
                    })
                allocations_df = pd.DataFrame(allocations_list)
                allocations_df.to_excel(writer, sheet_name='Allocations', index=False)
            else:
                pd.DataFrame(columns=['allocation_id', 'event_id', 'event_title', 'resource_id', 'resource_name', 'resource_type']).to_excel(
                    writer, sheet_name='Allocations', index=False
                )
        
        output.seek(0)
        
        # Return Excel file
        return Response(
            output.getvalue(),
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={
                'Content-Disposition': f'attachment; filename=event_scheduler_data_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
            }
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/export/events/excel', methods=['GET'])
def export_events_excel():
    """Export events to Excel."""
    try:
        events = execute_query('SELECT * FROM events ORDER BY start_time ASC', fetch=True)
        df = pd.DataFrame(events if events else [])
        
        output = BytesIO()
        df.to_excel(output, engine='openpyxl', index=False)
        output.seek(0)
        
        return Response(
            output.getvalue(),
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={
                'Content-Disposition': f'attachment; filename=events_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
            }
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/export/resources/excel', methods=['GET'])
def export_resources_excel():
    """Export resources to Excel."""
    try:
        resources = execute_query('SELECT * FROM resources ORDER BY resource_name ASC', fetch=True)
        df = pd.DataFrame(resources if resources else [])
        
        output = BytesIO()
        df.to_excel(output, engine='openpyxl', index=False)
        output.seek(0)
        
        return Response(
            output.getvalue(),
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={
                'Content-Disposition': f'attachment; filename=resources_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
            }
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# Serve static files (HTML, CSS, JS)
@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

@app.route('/<path:path>')
def serve_static(path):
    return send_from_directory('.', path)

if __name__ == '__main__':
    print('Starting Flask server...')
    print(f'Using {config.DB_TYPE.upper()} database')
    print('Server running on http://localhost:5000')
    print('API available at http://localhost:5000/api')
    app.run(debug=True, port=5000)
