import os
from flask import Flask, render_template, request
import pandas as pd

app = Flask(__name__)

# Carpeta donde se guardarán los archivos cargados temporalmente
UPLOAD_FOLDER = 'uploads'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Crear la carpeta de uploads si no existe
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

# Página principal con el formulario
@app.route("/", methods=["GET", "POST"])
def index():
    total_rows = None
    
    if request.method == "POST":
        # Obtener el archivo del formulario
        file = request.files.get("excel_file")
        
        if file:
            # Guardar el archivo en el directorio 'uploads'
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)

            try:
                # Guardar el archivo en el sistema de archivos
                file.save(file_path)

                # Leer el archivo Excel con Pandas
                df = pd.read_excel(file_path, header=None)  # Esto indica que la primera fila es la de los encabezados

                # Obtener el total de filas del archivo Excel
                total_rows = len(df)

                # Borrar el archivo después de analizarlo
                os.remove(file_path)

            except Exception as e:
                return f"Error al procesar el archivo: {e}"

    return render_template("index.html", total_rows=total_rows)


if __name__ == "__main__":
    app.run(debug=True)
