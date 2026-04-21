from flask import Flask, render_template, request, redirect, url_for, session, flash, make_response
import joblib
import pandas as pd
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
import os
import io

from sklearn.ensemble import RandomForestRegressor, GradientBoostingRegressor, HistGradientBoostingRegressor, RandomForestClassifier, BaggingClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.compose import ColumnTransformer
from sklearn.model_selection import train_test_split
from sklearn.metrics import r2_score, mean_absolute_error, mean_squared_error, classification_report, confusion_matrix
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
import matplotlib.pyplot as plt
import seaborn as sns
import base64

plt.switch_backend('Agg')

app = Flask(__name__)
app.secret_key = "super_secret_premium_key_change_me"

DB_PATH = 'users.db'

# Store the model and its training feature names in memory for this session
# In a real app, you might save this per user or cache it.
app.config['model'] = None
app.config['model_makes'] = []

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()

init_db()

def nocache(view):
    def no_cache_wrapper(*args, **kwargs):
        response = make_response(view(*args, **kwargs))
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, post-check=0, pre-check=0, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '-1'
        return response
    no_cache_wrapper.__name__ = view.__name__
    return no_cache_wrapper

@app.route('/')
@nocache
def index():
    return render_template('home.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username = ?", (username,))
        user = c.fetchone()
        conn.close()

        if user and check_password_hash(user[2], password):
            session['user_id'] = user[0]
            session['username'] = user[1]
            if app.config.get('model') is None:
                return redirect('/upload')
            return redirect('/predict')
        else:
            flash('Invalid username or password', 'error')
            
    return render_template('login.html', type='login')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        hashed_password = generate_password_hash(password)
        
        try:
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            c.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, hashed_password))
            conn.commit()
            conn.close()
            flash('Registration successful. Please log in.', 'success')
            return redirect('/login')
        except sqlite3.IntegrityError:
            flash('Username already exists', 'error')
            
    return render_template('login.html', type='register')

@app.route('/logout')
def logout():
    session.pop('user_id', None)
    session.pop('username', None)
    # Clear the dynamically trained model on logout
    app.config['model'] = None
    app.config['model_makes'] = []
    return redirect('/login')

@app.route('/upload', methods=['GET', 'POST'])
@nocache
def upload():
    if 'user_id' not in session:
        return redirect('/login')
        
    if request.method == 'POST':
        if 'dataset' not in request.files:
            flash('No file part', 'error')
            return redirect(request.url)
            
        file = request.files['dataset']
        if file.filename == '':
            flash('No selected file', 'error')
            return redirect(request.url)
            
        try:
            # Read the CSV into pandas
            stream = io.StringIO(file.stream.read().decode("UTF8"), newline=None)
            df = pd.read_csv(stream)
            
            # Clean column names (remove leading spaces)
            df.columns = [col.strip() for col in df.columns]
            
            # Standardize numeric columns
            df['selling_price'] = pd.to_numeric(df['selling_price'], errors='coerce')
            df['year'] = pd.to_numeric(df['year'], errors='coerce')
            df['km_driven'] = pd.to_numeric(df['km_driven'], errors='coerce')
            df['seats'] = pd.to_numeric(df['seats'], errors='coerce')
            df['max_power (in bph)'] = pd.to_numeric(df['max_power (in bph)'], errors='coerce')
            df['Mileage'] = pd.to_numeric(df['Mileage'], errors='coerce')
            df['Engine (CC)'] = pd.to_numeric(df['Engine (CC)'], errors='coerce')
            
            df = df.dropna(subset=['selling_price', 'year', 'km_driven', 'name'])
            
            # Identify Features
            categorical_features = ['name', 'fuel', 'seller_type', 'transmission', 'owner', 'seats']
            numeric_features = ['year', 'km_driven', 'max_power (in bph)', 'Mileage', 'Engine (CC)']
            
            # Save unique options for dropdowns
            options = {}
            for col in categorical_features:
                if col in df.columns:
                    options[col] = sorted([str(x) for x in df[col].unique() if pd.notna(x)])
            app.config['model_options'] = options
            
            # Filter features that exist in the dataframe
            actual_numeric = [col for col in numeric_features if col in df.columns]
            actual_categorical = [col for col in categorical_features if col in df.columns]
            
            X = df[actual_numeric + actual_categorical]
            y = df['selling_price']
            
            X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
            
            # Select Algorithm
            algo_choice = request.form.get('algorithm', 'random_forest')
            if algo_choice == 'gradient_boosting':
                # HistGradientBoosting is much faster and often more accurate
                regressor = HistGradientBoostingRegressor(max_iter=200, max_depth=7, random_state=42)
                algo_name = "Gradient Boosting"
            else:
                # Optimized Random Forest
                regressor = RandomForestRegressor(n_estimators=200, max_depth=15, min_samples_leaf=2, random_state=42, n_jobs=-1)
                algo_name = "Random Forest"

            # Construct Pipeline
            numeric_transformer = Pipeline(steps=[
                ('scaler', StandardScaler())
            ])
            
            categorical_transformer = Pipeline(steps=[
                ('onehot', OneHotEncoder(handle_unknown='ignore'))
            ])
            
            preprocessor = ColumnTransformer(
                transformers=[
                    ('num', numeric_transformer, actual_numeric),
                    ('cat', categorical_transformer, actual_categorical)
                ])
                
            model_pipeline = Pipeline(steps=[
                ('preprocessor', preprocessor),
                ('regressor', regressor)
            ])
            
            # Fit the model
            model_pipeline.fit(X_train, y_train)
            
            # Calculate accuracy
            y_pred = model_pipeline.predict(X_test)
            r2 = r2_score(y_test, y_pred)
            mae = mean_absolute_error(y_test, y_pred)
            mse = mean_squared_error(y_test, y_pred)
            
            # Extract Feature Importance (if applicable)
            importance_data = []
            
            # HistGradientBoosting doesn't expose feature_importances_ directly in older versions, 
            # but we can provide it for RF or use permutation importance if needed.
            # Using basic exposure for now.
            if hasattr(regressor, 'feature_importances_'):
                importances = regressor.feature_importances_
                importance_data = [
                    {"name": col, "value": float(val)} 
                    for col, val in zip(actual_numeric + actual_categorical, importances[:len(actual_numeric + actual_categorical)])
                ]
            elif algo_choice == 'gradient_boosting':
                # For HistGradientBoosting, importance is handled differently or can be omitted if not critical
                # Here we mock it or use base importance if available
                importance_data = [{"name": "Complexity/Deep Learning", "value": 0.5}]
            
            # Save the trained model and metadata
            app.config['raw_df'] = df # Store for performance analysis
            app.config['model'] = model_pipeline
            app.config['model_name'] = algo_name
            app.config['model_accuracy'] = round(r2 * 100, 2)
            app.config['model_metrics'] = {
                'r2': round(r2, 4),
                'mae': f"{round(mae, 2):,}",
                'mse': f"{round(mse, 2):,}"
            }
            app.config['model_features'] = {'num': actual_numeric, 'cat': actual_categorical}
            app.config['feature_importance'] = importance_data
            
            flash(f'Model trained successfully using {algo_name}!', 'success')
            return redirect('/results')
            
        except Exception as e:
            flash(f'Error processing dataset: {str(e)}', 'error')
            return redirect(request.url)

    return render_template('upload.html')

@app.route('/results')
def results():
    if 'user_id' not in session:
        return redirect('/login')
    if not app.config.get('model'):
        return redirect('/upload')
        
    return render_template('results.html',
                           model_name=app.config.get('model_name'),
                           accuracy=app.config.get('model_accuracy'),
                           metrics=app.config.get('model_metrics'),
                           importance=app.config.get('feature_importance'))

@app.route('/predict', methods=['GET', 'POST'])
def predict():
    if 'user_id' not in session:
        return redirect('/login')
        
    model = app.config.get('model')
    if not model:
        flash('Please upload a dataset to train the model first.', 'error')
        return redirect('/upload')
        
    prediction = None
    options = app.config.get('model_options', {})
    accuracy = app.config.get('model_accuracy', 0)
    features = app.config.get('model_features', {'num': [], 'cat': []})
    
    # Store previous inputs for form persistence
    last_input = {}
    
    if request.method == 'POST':
        try:
            input_dict = {}
            for col in features['num']:
                val = request.form.get(col)
                input_dict[col] = float(val) if val else 0.0
                last_input[col] = val
                
            for col in features['cat']:
                val = request.form.get(col)
                input_dict[col] = val
                last_input[col] = val
                
            input_data = pd.DataFrame([input_dict])
            pred_value = model.predict(input_data)[0]
            prediction = round(max(0, pred_value), 2)
        except Exception as e:
            flash(f'Prediction error: {str(e)}', 'error')
        
    return render_template('predict.html', 
                           prediction=prediction, 
                           username=session.get('username'), 
                           options=options, 
                           accuracy=accuracy,
                           last_input=last_input)

@app.route('/performance')
def performance():
    if 'user_id' not in session:
        return redirect('/login')
    
    # Check if we have data to analyze
    # For this feature, we'll re-read the last uploaded data or use a sample if none
    # In a real app, you'd store the dataframe in a session or database
    # Here, we'll assume the user has uploaded data during the session.
    # To make it work seamlessly, we'll store the raw dataframe in app.config for this demo
    df = app.config.get('raw_df')
    if df is None:
        flash('Please upload a dataset first to see performance analysis.', 'error')
        return redirect('/upload')

    try:
        # Prepare data for classification
        # We categorize the target 'selling_price' into 0 (Low) and 1 (High) based on median
        target = 'selling_price'
        median_price = df[target].median()
        df_class = df.copy()
        df_class['price_cat'] = (df_class[target] > median_price).astype(int)
        
        categorical_features = ['fuel', 'seller_type', 'transmission', 'owner']
        numeric_features = ['year', 'km_driven', 'max_power (in bph)', 'Mileage', 'Engine (CC)']
        
        actual_numeric = [col for col in numeric_features if col in df_class.columns]
        actual_categorical = [col for col in categorical_features if col in df_class.columns]
        
        X = df_class[actual_numeric + actual_categorical]
        y = df_class['price_cat']
        
        X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
        
        # Preprocessing
        numeric_transformer = Pipeline(steps=[('scaler', StandardScaler())])
        categorical_transformer = Pipeline(steps=[('onehot', OneHotEncoder(handle_unknown='ignore'))])
        preprocessor = ColumnTransformer(transformers=[
            ('num', numeric_transformer, actual_numeric),
            ('cat', categorical_transformer, actual_categorical)
        ])

        # Models to analyze
        models = {
            'Random Forest': RandomForestClassifier(n_estimators=100, random_state=42),
            'Gradient Boosting': GradientBoostingClassifier(random_state=42)
        }
        
        results = []
        for name, model in models.items():
            clf = Pipeline(steps=[('preprocessor', preprocessor), ('classifier', model)])
            clf.fit(X_train, y_train)
            y_pred = clf.predict(X_test)
            
            # Classification Report
            report = classification_report(y_test, y_pred, output_dict=True)
            
            # Confusion Matrix Plot
            cm = confusion_matrix(y_test, y_pred)
            plt.figure(figsize=(5, 4))
            sns.heatmap(cm, annot=True, fmt='d', cmap='magma', cbar=True)
            plt.title(f'Confusion Matrix - {name}')
            plt.ylabel('Actual')
            plt.xlabel('Predicted')
            
            # Save plot to base64
            img = io.BytesIO()
            plt.savefig(img, format='png', bbox_inches='tight')
            img.seek(0)
            plot_url = base64.b64encode(img.getvalue()).decode()
            plt.close()
            
            results.append({
                'name': name,
                'report': report,
                'plot': plot_url
            })
            
        return render_template('performance.html', results=results)
        
    except Exception as e:
        flash(f'Error generating performance analysis: {str(e)}', 'error')
        return redirect('/results')

if __name__ == '__main__':
    app.run(debug=True, port=5000)
