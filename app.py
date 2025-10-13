import os
from flask import Flask, render_template, request, session
import pandas as pd
from dotenv import load_dotenv
import pyodbc
import json

load_dotenv()

app = Flask(__name__)
app.secret_key = 'f99f94aa37b3c66e188463f4046689e85e0cd590263dab1f'  # Cambia esto por una clave secreta segura

def get_db_connection():
    server = os.getenv('DB_SERVER', 'SALVADOR')
    database = os.getenv('DB_NAME', 'EscaleAppBD')
    # Using Windows Authentication
    connection_string = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={server};DATABASE={database};Trusted_Connection=yes;"
    try:
        conn = pyodbc.connect(connection_string)
        return conn
    except Exception as e:
        print(f"Error connecting to DB: {e}")
        return None

def get_table_schema(conn, table_name):
    """
    Retrieve the schema (columns and data types) of a table.
    Returns a dict {column: (data_type, max_length)} or None if table doesn't exist.
    """
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        query = """
        SELECT COLUMN_NAME, DATA_TYPE, CHARACTER_MAXIMUM_LENGTH
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_NAME = ?
        ORDER BY ORDINAL_POSITION
        """
        cursor.execute(query, (table_name,))
        columns = cursor.fetchall()
        schema = {row.COLUMN_NAME: (row.DATA_TYPE, row.CHARACTER_MAXIMUM_LENGTH) for row in columns}
        return schema if schema else None
    except Exception as e:
        print(f"Error retrieving table schema: {e}")
        return None
    finally:
        cursor.close()

# Carpeta donde se guardarán los archivos cargados temporalmente
UPLOAD_FOLDER = 'uploads'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Crear la carpeta de uploads si no existe
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

# Página principal con el formulario
@app.route("/", methods=["GET", "POST"])
def index():
    message = None
    columns = None
    data = None
    file_path = session.get('file_path')
    if file_path and os.path.exists(file_path):
        df = pd.read_excel(file_path, header=0)
        columns = df.columns.tolist()
        data = df.head(10).values.tolist()

    if request.method == "POST":
        if 'excel_file' in request.files:
            file = request.files['excel_file']
            if file and file.filename:
                file_path = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
                try:
                    file.save(file_path)
                    df = pd.read_excel(file_path, header=0)
                    session['file_path'] = file_path
                    columns = df.columns.tolist()
                    data = df.head(10).values.tolist()
                    message = f"Archivo cargado. Total de filas: {len(df)}"
                except Exception as e:
                    message = f"Error al procesar el archivo: {e}"
        elif 'insert_data' in request.form:
            table_name = request.form.get('table_name', '').strip()
            selected_columns = request.form.getlist('columns')
            file_path = session.get('file_path')
            if not file_path or not os.path.exists(file_path):
                message = "No hay datos para insertar. Sube un archivo primero."
            elif not table_name or len(table_name) < 1 or not selected_columns:
                message = "Proporciona un nombre de tabla válido y selecciona al menos una columna."
            else:
                # Basic validation for table_name: alphanumeric + underscore
                if not table_name.replace('_', '').isalnum():
                    message = "El nombre de la tabla debe ser alfanumérico con guiones bajos opcionales."
                else:
                    df = pd.read_excel(file_path, header=0)
                    if not all(col in df.columns for col in selected_columns):
                        message = "Una o más columnas seleccionadas no existen."
                    else:
                        conn = get_db_connection()
                        if not conn:
                            message = "Error de conexión a la base de datos. Verifica tu .env."
                        else:
                            schema = get_table_schema(conn, table_name)
                            validation_error = None
                            if schema is not None:
                                # Validate selected columns against existing schema
                                for col in selected_columns:
                                    if col not in schema:
                                        validation_error = f"La columna '{col}' no existe en la tabla '{table_name}'."
                                        break
                                    data_type, max_length = schema[col]
                                    data_type = data_type.lower()
                                    col_data = df[col].astype(str).str.strip()
                                    if data_type in ['int', 'bigint', 'smallint', 'tinyint']:
                                        if not all(val.strip() == '' or (val.strip().lstrip('-').isdigit() and '.' not in val.strip()) for val in col_data):
                                            validation_error = f"La columna '{col}' contiene datos no enteros, pero la tabla espera tipo {data_type}."
                                            break
                                    elif data_type in ['float', 'real', 'decimal', 'numeric', 'money']:
                                        try:
                                            pd.to_numeric(col_data, errors='raise')
                                        except ValueError:
                                            validation_error = f"La columna '{col}' contiene datos no numéricos, pero la tabla espera tipo {data_type}."
                                            break
                                    elif data_type in ['varchar', 'nvarchar', 'char', 'nchar'] and max_length is not None:
                                        # Truncate data that exceeds max_length
                                        df[col] = df[col].astype(str).str[:max_length]
                                    # For text types (text, ntext, etc.), no validation needed
                            if validation_error:
                                message = validation_error
                                conn.close()
                            else:
                                cursor = conn.cursor()
                                try:
                                    # Create table if not exists
                                    columns_def = ', '.join([f'[{col}] NVARCHAR(MAX)' for col in selected_columns])
                                    create_query = f"""
                                    IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = '{table_name}')
                                    CREATE TABLE [{table_name}] ({columns_def})
                                    """
                                    cursor.execute(create_query)

                                    # Prepare insert
                                    insert_columns = ', '.join([f'[{col}]' for col in selected_columns])
                                    insert_placeholders = ', '.join(['?' for _ in selected_columns])
                                    insert_query = f"INSERT INTO [{table_name}] ({insert_columns}) VALUES ({insert_placeholders})"

                                    # Get values
                                    values_list = [tuple(str(val) for val in row) for _, row in df[selected_columns].iterrows()]

                                    cursor.executemany(insert_query, values_list)
                                    conn.commit()
                                    os.remove(file_path)
                                    session.pop('file_path', None)
                                    message = f"Datos insertados correctamente en la tabla '{table_name}'. Filas insertadas: {len(values_list)}"
                                except Exception as e:
                                    message = f"Error al insertar datos: {str(e)}"
                                finally:
                                    cursor.close()
                                    conn.close()
    return render_template("index.html", message=message, columns=columns, data=data)


if __name__ == "__main__":
    app.run(debug=True)
