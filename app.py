import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import hashlib
import os
import io
import altair as alt
from pymongo import MongoClient
from bson import ObjectId

# ==================== CONEXIÓN MONGODB (adaptado para Streamlit Cloud) ====================
MONGODB_URI = st.secrets["MONGODB_URI"]

if not MONGODB_URI:
    st.error("❌ No se encontró MONGODB_URI en los Secrets de Streamlit Community Cloud")
    st.stop()

client = MongoClient(MONGODB_URI)
db = client["bolis_dulces"]

products_col = db["products"]
batches_col = db["product_batches"]
sales_col = db["sales"]
expenses_col = db["expenses"]
assets_col = db["assets"]
suppliers_col = db["suppliers"]
settings_col = db["settings"]

st.set_page_config(page_title="Bolis & Dulces: Control Total", page_icon="🍧", layout="wide")

# ==================== SETTINGS ====================
def save_settings(settings: dict):
    settings_col.update_one({}, {"$set": settings}, upsert=True)

def load_settings() -> dict:
    doc = settings_col.find_one({})
    if doc and "_id" in doc:
        del doc["_id"]
    if not doc:
        default = {
            'brand_color': '#FF69B4', 'accent_color': '#FFD700', 'logo_path': None,
            'corte_semana': 'sábado', 'moneda': 'MXN', 'margen_objetivo': '0.4',
            'pin_hash': None, 'onboarded': 'False'
        }
        save_settings(default)
        return default
    return doc

# ==================== INICIALIZACIÓN ====================
def init_mongodb():
    products_col.create_index("nombre", unique=True)
    suppliers_col.create_index("nombre", unique=True)

    if products_col.count_documents({}) == 0:
        suppliers = [
            {"nombre": "Proveedor General", "contacto": "contacto@proveedor.com", "notas": "Proveedor de insumos"},
            {"nombre": "Proveedor Dulces", "contacto": "dulces@proveedor.com", "notas": "Proveedor de dulces"}
        ]
        suppliers_col.insert_many(suppliers)

        products = [
            {"nombre": "Boli de Fresa", "categoria": "boli", "unidad": "pza", "precio_venta": 15.0, "activo": True, "stock_min": 10, "emoji": "🍓", "color_hex": "#FF0000", "costo_promedio": 0.0, "inventario": 0},
            {"nombre": "Boli de Mango", "categoria": "boli", "unidad": "pza", "precio_venta": 15.0, "activo": True, "stock_min": 10, "emoji": "🥭", "color_hex": "#FFA500", "costo_promedio": 0.0, "inventario": 0},
            {"nombre": "Boli de Limón", "categoria": "boli", "unidad": "pza", "precio_venta": 15.0, "activo": True, "stock_min": 10, "emoji": "🍋", "color_hex": "#FFFF00", "costo_promedio": 0.0, "inventario": 0},
            {"nombre": "Boli de Chocolate", "categoria": "boli", "unidad": "pza", "precio_venta": 18.0, "activo": True, "stock_min": 10, "emoji": "🍫", "color_hex": "#8B4513", "costo_promedio": 0.0, "inventario": 0},
            {"nombre": "Boli de Vainilla", "categoria": "boli", "unidad": "pza", "precio_venta": 15.0, "activo": True, "stock_min": 10, "emoji": "🍨", "color_hex": "#F5F5DC", "costo_promedio": 0.0, "inventario": 0},
            {"nombre": "Dulce de Tamarindo", "categoria": "dulce", "unidad": "pza", "precio_venta": 10.0, "activo": True, "stock_min": 15, "emoji": "🌶️", "color_hex": "#A52A2A", "costo_promedio": 0.0, "inventario": 0},
            {"nombre": "Dulce de Coco", "categoria": "dulce", "unidad": "pza", "precio_venta": 12.0, "activo": True, "stock_min": 15, "emoji": "🥥", "color_hex": "#FFFFFF", "costo_promedio": 0.0, "inventario": 0},
            {"nombre": "Dulce de Piña", "categoria": "dulce", "unidad": "pza", "precio_venta": 10.0, "activo": True, "stock_min": 15, "emoji": "🍍", "color_hex": "#FFD700", "costo_promedio": 0.0, "inventario": 0},
            {"nombre": "Boli de Nutella", "categoria": "boli", "unidad": "pza", "precio_venta": 20.0, "activo": True, "stock_min": 10, "emoji": "🌰", "color_hex": "#654321", "costo_promedio": 0.0, "inventario": 0},
            {"nombre": "Dulce de Mazapán", "categoria": "dulce", "unidad": "pza", "precio_venta": 8.0, "activo": True, "stock_min": 20, "emoji": "🥜", "color_hex": "#D2B48C", "costo_promedio": 0.0, "inventario": 0},
        ]
        products_col.insert_many(products)

        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        supplier_names = ["Proveedor General", "Proveedor Dulces"]

        for i, prod in enumerate(products):
            batches_col.insert_one({
                "product_id": prod["nombre"],
                "fecha_compra": today,
                "proveedor_id": supplier_names[i % 2],
                "cantidad": 100,
                "costo_unitario": 8.0 + i,
                "notas": "Compra inicial"
            })
            products_col.update_one({"nombre": prod["nombre"]}, {"$set": {"costo_promedio": 8.0 + i}})

        sales_date = (datetime.now() - timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)
        for i, prod in enumerate(products):
            sales_col.insert_one({
                "fecha": sales_date,
                "product_id": prod["nombre"],
                "cantidad": 20 + i,
                "precio_unitario": 15.0 + i * 0.5,
                "canal": "mostrador",
                "notas": "Venta ejemplo",
                "costo_unitario": 8.0 + i
            })

    # ==================== MIGRACIÓN AUTOMÁTICA ====================
    if products_col.count_documents({"inventario": {"$exists": False}}) > 0:
        for prod in list(products_col.find({}, {"nombre": 1})):
            name = prod["nombre"]
            purchases = list(batches_col.aggregate([{"$match": {"product_id": name}}, {"$group": {"_id": None, "total": {"$sum": "$cantidad"}}}]))
            purchases_total = purchases[0]["total"] if purchases else 0
            sales_total = list(sales_col.aggregate([{"$match": {"product_id": name}}, {"$group": {"_id": None, "total": {"$sum": "$cantidad"}}}]))
            sales_total = sales_total[0]["total"] if sales_total else 0
            stock = purchases_total - sales_total
            products_col.update_one({"nombre": name}, {"$set": {"inventario": stock}})

# ==================== FUNCIONES CLAVE ====================
def get_stock(product_name: str) -> float:
    prod = products_col.find_one({"nombre": product_name}, {"inventario": 1})
    return float(prod.get("inventario", 0)) if prod else 0.0

def update_costo_promedio(product_name: str, cantidad_compra: float, costo_unitario: float):
    producto = products_col.find_one({"nombre": product_name}, {"inventario": 1, "costo_promedio": 1})
    if not producto: return
    inventario_actual = producto.get("inventario", 0)
    costo_actual = producto.get("costo_promedio", 0.0)
    total_costo_anterior = inventario_actual * costo_actual
    total_costo_compra = cantidad_compra * costo_unitario
    nuevo_inventario = inventario_actual + cantidad_compra
    if nuevo_inventario > 0:
        nuevo_promedio = (total_costo_anterior + total_costo_compra) / nuevo_inventario
    else:
        nuevo_promedio = costo_unitario
    products_col.update_one(
        {"nombre": product_name},
        {
            "$set": {
                "costo_promedio": round(nuevo_promedio, 4),
                "inventario": nuevo_inventario
            }
        }
    )

def get_current_week_dates(corte_semana: str):
    days = {'lunes':0,'martes':1,'miércoles':2,'jueves':3,'viernes':4,'sábado':5,'domingo':6}
    today = datetime.today().date()
    corte_num = days.get(corte_semana, 5)
    days_to_corte = (corte_num - today.weekday()) % 7
    if days_to_corte == 0: days_to_corte = 7
    end_week = today + timedelta(days=days_to_corte)
    start_week = end_week - timedelta(days=6)
    return start_week, end_week

def get_previous_week_dates(start_current):
    end_prev = start_current - timedelta(days=1)
    start_prev = end_prev - timedelta(days=6)
    return start_prev, end_prev

def calc_kpis(start_date, end_date):
    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date, datetime.max.time())
    sales = list(sales_col.find({"fecha": {"$gte": start_dt, "$lte": end_dt}}))
    sales_df = pd.DataFrame(sales)
    if sales_df.empty: return 0, 0, 0, 0, 0
    sales_df['cantidad'] = pd.to_numeric(sales_df.get('cantidad', 0), errors='coerce')
    sales_df['precio_unitario'] = pd.to_numeric(sales_df.get('precio_unitario', 0), errors='coerce')
    sales_df['costo_unitario'] = pd.to_numeric(sales_df.get('costo_unitario', 0), errors='coerce')
    ingresos = (sales_df['cantidad'] * sales_df['precio_unitario']).sum()
    cogs = (sales_df['cantidad'] * sales_df['costo_unitario']).sum()
    utilidad_bruta = ingresos - cogs
    expenses = list(expenses_col.find({"fecha": {"$gte": start_dt, "$lte": end_dt}}))
    gastos = pd.to_numeric(pd.DataFrame(expenses).get('monto', 0), errors='coerce').sum() if expenses else 0
    dep_total = 0
    for asset in assets_col.find():
        dep_mensual = (asset.get('costo', 0) - asset.get('valor_residual', 0)) / max(asset.get('vida_util_meses', 1), 1)
        dep_total += dep_mensual * 7 / 30
    gastos_total = gastos + dep_total
    utilidad_neta = utilidad_bruta - gastos_total
    return ingresos, cogs, utilidad_bruta, gastos_total, utilidad_neta

def charts_ventas_por_sabor(start, end):
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    sales = list(sales_col.find({"fecha": {"$gte": start_dt, "$lte": end_dt}}))
    if not sales: return alt.Chart(pd.DataFrame()).mark_bar().encode()
    df = pd.DataFrame(sales)
    df['cantidad'] = pd.to_numeric(df.get('cantidad', 0), errors='coerce')
    grouped = df.groupby('product_id')['cantidad'].sum().reset_index()
    products = list(products_col.find({}, {"nombre": 1}))
    merged = grouped.merge(pd.DataFrame(products), left_on='product_id', right_on='nombre', how='left')
    return alt.Chart(merged).mark_bar().encode(x='nombre', y='cantidad', tooltip=['nombre', 'cantidad']).properties(title='Ventas por Sabor')

def charts_mix_categorias(start, end):
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    sales = list(sales_col.find({"fecha": {"$gte": start_dt, "$lte": end_dt}}))
    if not sales: return alt.Chart(pd.DataFrame()).mark_arc().encode()
    df = pd.DataFrame(sales)
    df['cantidad'] = pd.to_numeric(df.get('cantidad', 0), errors='coerce')
    products = list(products_col.find({}, {"categoria": 1, "nombre": 1}))
    merged = df.merge(pd.DataFrame(products), left_on='product_id', right_on='nombre')
    grouped = merged.groupby('categoria')['cantidad'].sum().reset_index()
    return alt.Chart(grouped).mark_arc().encode(theta='cantidad', color='categoria', tooltip=['categoria', 'cantidad']).properties(title='Mix por Categoría')

# ==================== INICIALIZACIÓN ====================
init_mongodb()
settings = load_settings()

# ==================== ESTILOS ====================
st.markdown(f"""
<style>
    [data-testid="stAppViewContainer"] {{ background-color: {settings.get('brand_color', '#FF69B4')}; }}
    [data-testid="stHeader"] {{ background-color: {settings.get('brand_color', '#FF69B4')}; }}
    button {{ background-color: {settings.get('accent_color', '#FFD700')}; }}
    section[data-testid="stSidebar"] {{ min-width: 235px !important; max-width: 255px !important; padding-top: 0.3rem !important; }}
    section[data-testid="stSidebar"] .stButton button {{ height: 34px !important; font-size: 0.90rem !important; padding: 3px 10px !important; margin: 1px 0 !important; border-radius: 8px !important; }}
</style>
""", unsafe_allow_html=True)

if settings.get('logo_path'):
    st.image(settings['logo_path'], use_column_width=True)

# ====================== AUTENTICACIÓN Y ONBOARDING ======================
if 'authenticated' not in st.session_state: st.session_state.authenticated = False
if not st.session_state.authenticated:
    password = st.text_input("Ingresa la contraseña de acceso", type="password")
    if st.button("Acceder"):
        if password == os.getenv("PUBLIC_ACCESS_PASSWORD", "ia_negocios"):
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("Contraseña incorrecta")
    st.stop()

if 'logged_in' not in st.session_state: st.session_state.logged_in = False
if not st.session_state.logged_in:
    pin_hash = settings.get("pin_hash")
    if pin_hash:
        pin = st.text_input("Ingresa tu PIN", type="password")
        if st.button("Entrar"):
            if hashlib.sha256(pin.encode()).hexdigest() == pin_hash:
                st.session_state.logged_in = True
                st.rerun()
            else:
                st.error("PIN incorrecto")
        st.stop()
    else:
        st.session_state.logged_in = True

if settings.get('onboarded') != 'True':
    st.header("¡Bienvenido a Bolis & Dulces: Control Total! 🍧")
    with st.form("Configuración Inicial"):
        brand_color = st.color_picker("Color de marca", '#FF69B4')
        accent_color = st.color_picker("Color de acento", '#FFD700')
        logo = st.file_uploader("Logo (opcional)", type=['png','jpg'])
        corte_semana = st.selectbox("Día de corte semanal", ['lunes','martes','miércoles','jueves','viernes','sábado','domingo'], index=5)
        if st.form_submit_button("Guardar y Empezar"):
            new_settings = load_settings()
            new_settings['brand_color'] = brand_color
            new_settings['accent_color'] = accent_color
            if logo:
                with open('logo.png', 'wb') as f: f.write(logo.getbuffer())
                new_settings['logo_path'] = 'logo.png'
            new_settings['corte_semana'] = corte_semana
            new_settings['onboarded'] = 'True'
            save_settings(new_settings)
            st.success("¡Listo!")
            st.rerun()
    st.stop()

# ====================== SIDEBAR ======================
if "current_page" not in st.session_state: st.session_state.current_page = "📊 Dashboard"

with st.sidebar:
    if settings.get('logo_path'): st.image(settings['logo_path'], use_column_width=True)
    st.title("Bolis & Dulces 🍧")
    st.markdown("---")
    st.markdown("**📍 OPERACIONES DIARIAS**")
    for label, page_name in [("📈 Ventas", "📈 Ventas"), ("🛒 Compras", "🛒 Compras"), ("📦 Inventario", "📦 Inventario")]:
        if st.button(label, use_container_width=True, type="primary" if st.session_state.current_page == page_name else "secondary"):
            st.session_state.current_page = page_name
            st.rerun()
    st.markdown("---")
    st.markdown("**💰 FINANZAS**")
    for label, page_name in [("📊 Dashboard", "📊 Dashboard"), ("💸 Gastos & Depreciación", "💸 Gastos & Depreciación"), ("📊 Reportes", "📊 Reportes")]:
        if st.button(label, use_container_width=True, type="primary" if st.session_state.current_page == page_name else "secondary"):
            st.session_state.current_page = page_name
            st.rerun()
    st.markdown("---")
    st.markdown("**🛠️ ADMINISTRACIÓN**")
    for label, page_name in [("🗂️ Catálogo & Proveedores", "🗂️ Catálogo & Proveedores"), ("⚙️ Configuración", "⚙️ Configuración")]:
        if st.button(label, use_container_width=True, type="primary" if st.session_state.current_page == page_name else "secondary"):
            st.session_state.current_page = page_name
            st.rerun()
    st.markdown("---")
    if st.button("🔄 Actualizar Todo", type="secondary", use_container_width=True):
        st.cache_data.clear()
        st.success("✅ Todo actualizado")
        st.rerun()

page = st.session_state.current_page

# ====================== PÁGINAS ======================
if page == "📊 Dashboard":
    st.header("Dashboard 🍧")
    corte = settings.get('corte_semana', 'sábado')
    start_week, end_week = get_current_week_dates(corte)
    start_prev, end_prev = get_previous_week_dates(start_week)
    ingresos, cogs, ub, gastos, un = calc_kpis(start_week, end_week)
    ingresos_prev, cogs_prev, ub_prev, gastos_prev, un_prev = calc_kpis(start_prev, end_prev)
    moneda = settings.get('moneda', 'MXN')
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Ingresos", f"{ingresos:.2f} {moneda}", f"{ingresos - ingresos_prev:.2f}")
    col2.metric("COGS", f"{cogs:.2f} {moneda}", f"{cogs - cogs_prev:.2f}")
    col3.metric("Utilidad Bruta", f"{ub:.2f} {moneda}", f"{ub - ub_prev:.2f}")
    col4.metric("Gastos", f"{gastos:.2f} {moneda}", f"{gastos - gastos_prev:.2f}")
    col5.metric("Utilidad Neta", f"{un:.2f} {moneda}", f"{un - un_prev:.2f}")
    st.altair_chart(charts_ventas_por_sabor(start_week, end_week), use_container_width=True)
    st.altair_chart(charts_mix_categorias(start_week, end_week), use_container_width=True)

elif page == "📈 Ventas":
    st.header("Ventas 📈")
    st.subheader("Registrar Nueva Venta")
    with st.form("venta_directa"):
        fecha = st.date_input("Fecha", datetime.today())
        products = list(products_col.find({}, {"nombre": 1, "precio_venta": 1, "costo_promedio": 1}))
        product_name = st.selectbox("Producto", [p["nombre"] for p in products])
        prod = next((p for p in products if p["nombre"] == product_name), None)
        cantidad = st.number_input("Cantidad", min_value=1, step=1)
        precio = st.number_input("Precio Unitario", min_value=0.01, step=0.01, value=prod["precio_venta"] if prod else 0.0)
        canal = st.selectbox("Canal", ["mostrador", "encargo", "otro"])
        notas = st.text_input("Notas")
        if st.form_submit_button("Registrar Venta"):
            if cantidad < 1 or precio <= 0:
                st.error("❌ Cantidad ≥ 1 y precio > 0")
            else:
                sales_col.insert_one({
                    "fecha": datetime.combine(fecha, datetime.min.time()),
                    "product_id": product_name,
                    "cantidad": cantidad,
                    "precio_unitario": precio,
                    "canal": canal,
                    "notas": notas,
                    "costo_unitario": prod.get("costo_promedio", 0.0) if prod else 0.0
                })
                prod_doc = products_col.find_one({"nombre": product_name}, {"inventario": 1})
                if prod_doc:
                    nuevo_inv = prod_doc.get("inventario", 0) - cantidad
                    products_col.update_one({"nombre": product_name}, {"$set": {"inventario": max(0, nuevo_inv)}})
                st.success("✅ Venta registrada y inventario actualizado!")
                st.cache_data.clear()
                st.rerun()
    st.subheader("Histórico de Ventas")
    sales = list(sales_col.find().sort("fecha", -1))
    sales_df = pd.DataFrame(sales)
    if not sales_df.empty:
        st.dataframe(sales_df[['fecha', 'product_id', 'cantidad', 'precio_unitario', 'canal', 'notas']], use_container_width=True)
    if st.button("📥 Exportar Ventas a Excel", type="primary"):
        buffer = io.BytesIO()
        sales_df.to_excel(buffer, index=False)
        buffer.seek(0)
        st.download_button("✅ Descargar Ventas.xlsx", buffer, "Ventas.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    with st.expander("🗑️ Eliminar Venta"):
        sales_list = list(sales_col.find({}, {"_id": 1, "fecha": 1, "product_id": 1, "cantidad": 1}))
        if sales_list:
            options = [f"{s['fecha'].date()} - {s['product_id']} ({s['cantidad']}) | {str(s['_id'])}" for s in sales_list]
            selected = st.selectbox("Selecciona la venta a eliminar", options)
            if st.button("🗑️ Eliminar esta venta", type="primary"):
                doc_id = selected.split(" | ")[-1]
                sales_col.delete_one({"_id": ObjectId(doc_id)})
                st.success("✅ Venta eliminada")
                st.cache_data.clear()
                st.rerun()

elif page == "🛒 Compras":
    st.header("Compras 🛒")
    with st.form("compra_form"):
        fecha = st.date_input("Fecha de Compra", datetime.today())
        suppliers = list(suppliers_col.find({}, {"nombre": 1}))
        supplier_name = st.selectbox("Proveedor", [s["nombre"] for s in suppliers])
        products = list(products_col.find({}, {"nombre": 1}))
        product_name = st.selectbox("Producto", [p["nombre"] for p in products])
        cantidad = st.number_input("Cantidad", min_value=1, step=1)
        costo_unit = st.number_input("Costo Unitario", min_value=0.01, step=0.01)
        notas = st.text_input("Notas")
        if st.form_submit_button("Registrar Compra"):
            if cantidad < 1 or costo_unit <= 0:
                st.error("❌ Cantidad ≥ 1 y costo > 0")
            else:
                batches_col.insert_one({
                    "product_id": product_name,
                    "fecha_compra": datetime.combine(fecha, datetime.min.time()),
                    "proveedor_id": supplier_name,
                    "cantidad": cantidad,
                    "costo_unitario": costo_unit,
                    "notas": notas
                })
                update_costo_promedio(product_name, cantidad, costo_unit)
                st.success("✅ Compra registrada y costo promedio + inventario actualizados!")
                st.cache_data.clear()
                st.rerun()
    st.subheader("Histórico de Compras")
    batches = list(batches_col.find().sort("fecha_compra", -1))
    batches_df = pd.DataFrame(batches)
    if not batches_df.empty:
        st.dataframe(batches_df[['fecha_compra', 'product_id', 'proveedor_id', 'cantidad', 'costo_unitario']], use_container_width=True)
    if st.button("📥 Exportar Compras a Excel", type="primary"):
        buffer = io.BytesIO()
        batches_df.to_excel(buffer, index=False)
        buffer.seek(0)
        st.download_button("✅ Descargar Compras.xlsx", buffer, "Compras.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    with st.expander("🗑️ Eliminar Compras Registradas"):
        batches_list = list(batches_col.find({}, {"_id": 1, "fecha_compra": 1, "product_id": 1, "cantidad": 1}))
        if batches_list:
            options = [f"{b['fecha_compra'].date()} - {b['product_id']} ({b['cantidad']}) | {str(b['_id'])}" for b in batches_list]
            selected = st.selectbox("Selecciona la compra a eliminar", options, key="del_batch")
            if st.button("🗑️ Eliminar esta compra", type="primary"):
                doc_id = selected.split(" | ")[-1]
                batches_col.delete_one({"_id": ObjectId(doc_id)})
                st.success("✅ Compra eliminada")
                st.cache_data.clear()
                st.rerun()

elif page == "📦 Inventario":
    st.header("Inventario 📦")
    products = list(products_col.find({}, {"_id": 0}))
    data = []
    for row in products:
        stock = get_stock(row['nombre'])
        alerta = "🟢" if stock >= row.get('stock_min', 0) else "🔴"
        data.append({'Nombre': row['nombre'] + (row.get('emoji') or ''), 'Stock': stock, 'Mínimo': row.get('stock_min', 0), 'Alerta': alerta, 'Costo Promedio': row.get('costo_promedio', 0), 'Precio Venta': row.get('precio_venta', 0)})
    st.table(data)
    inventario_df = pd.DataFrame(data)
    if st.button("📥 Exportar Inventario a Excel", type="primary"):
        buffer = io.BytesIO()
        inventario_df.to_excel(buffer, index=False)
        buffer.seek(0)
        st.download_button("✅ Descargar Inventario.xlsx", buffer, "Inventario.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.subheader("Editar Producto")
    products_list = list(products_col.find({}, {"nombre": 1}))
    pid = st.selectbox("Seleccionar producto", [p["nombre"] for p in products_list])
    prod = products_col.find_one({"nombre": pid})
    with st.form("edit_prod"):
        precio = st.number_input("Precio Venta", min_value=0.01, step=0.01, value=prod.get("precio_venta", 0.0))
        stock_min = st.number_input("Stock Mínimo", min_value=0, step=1, value=prod.get("stock_min", 0))
        activo = st.checkbox("Activo", value=prod.get("activo", True))
        emoji = st.text_input("Emoji", value=prod.get("emoji", ""))
        color = st.color_picker("Color", prod.get("color_hex", "#FF0000"))
        if st.form_submit_button("Actualizar"):
            products_col.update_one({"nombre": pid}, {"$set": {"precio_venta": precio, "stock_min": stock_min, "activo": activo, "emoji": emoji, "color_hex": color}})
            st.success("✅ Producto actualizado!")
            st.cache_data.clear()
            st.rerun()
    with st.expander("🗑️ Eliminar Producto (Cuidado)"):
        st.warning("⚠️ Se borrarán también todas sus compras y ventas.")
        prod_to_delete = st.selectbox("Producto a eliminar", [p["nombre"] for p in products_list], key="del_prod")
        if st.button("🗑️ Eliminar este producto", type="primary"):
            sales_col.delete_many({"product_id": prod_to_delete})
            batches_col.delete_many({"product_id": prod_to_delete})
            products_col.delete_one({"nombre": prod_to_delete})
            st.success("Producto y registros asociados eliminados")
            st.cache_data.clear()
            st.rerun()

# ====================== SOLO ESTAS DOS PÁGINAS SE RESTAURARON ======================
elif page == "💸 Gastos & Depreciación":
    st.header("Gastos & Depreciación 💸")
    tabs = st.tabs(["Registrar Gasto", "Registrar Activo", "Ver Gastos"])
    with tabs[0]:
        with st.form("gasto_form"):
            fecha = st.date_input("Fecha", datetime.today())
            categoria = st.selectbox("Categoría", ["insumos", "servicios", "transporte", "otros"])
            monto = st.number_input("Monto", min_value=0.01, step=0.01)
            desc = st.text_input("Descripción")
            metodo = st.text_input("Método de Pago (opcional)")
            tipo = st.selectbox("Fijo/Variable", ["fijo", "variable"])
            if st.form_submit_button("Registrar"):
                expenses_col.insert_one({"fecha": datetime.combine(fecha, datetime.min.time()), "categoria": categoria, "monto": monto, "descripcion": desc, "metodo_pago": metodo, "fijo_variable": tipo})
                st.success("✅ Gasto registrado!")
                st.cache_data.clear()
                st.rerun()
    with tabs[1]:
        with st.form("activo_form"):
            nombre = st.text_input("Nombre del Activo")
            fecha = st.date_input("Fecha Compra", datetime.today())
            costo = st.number_input("Costo", min_value=0.01, step=0.01)
            vida = st.number_input("Vida Útil (meses)", min_value=1, step=1)
            residual = st.number_input("Valor Residual", value=0.0)
            if st.form_submit_button("Registrar"):
                assets_col.insert_one({"nombre": nombre, "fecha_compra": datetime.combine(fecha, datetime.min.time()), "costo": costo, "vida_util_meses": vida, "valor_residual": residual})
                st.success("✅ Activo registrado!")
                st.cache_data.clear()
                st.rerun()
    with tabs[2]:
        expenses = list(expenses_col.find().sort("fecha", -1))
        expenses_df = pd.DataFrame(expenses)
        if not expenses_df.empty:
            st.dataframe(expenses_df, use_container_width=True)
        if st.button("📥 Exportar Gastos a Excel", type="primary"):
            buffer = io.BytesIO()
            expenses_df.to_excel(buffer, index=False)
            buffer.seek(0)
            st.download_button("✅ Descargar Gastos.xlsx", buffer, "Gastos.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        with st.expander("🗑️ Eliminar Gasto"):
            expenses_list = list(expenses_col.find({}, {"_id": 1, "fecha": 1, "descripcion": 1, "monto": 1}))
            if expenses_list:
                options = [f"{e['fecha'].date()} - {e.get('descripcion','Gasto')} ({e['monto']}) | {str(e['_id'])}" for e in expenses_list]
                selected = st.selectbox("Selecciona gasto a eliminar", options, key="del_exp")
                if st.button("🗑️ Eliminar este gasto", type="primary"):
                    doc_id = selected.split(" | ")[-1]
                    expenses_col.delete_one({"_id": ObjectId(doc_id)})
                    st.success("✅ Gasto eliminado")
                    st.cache_data.clear()
                    st.rerun()

elif page == "📊 Reportes":
    st.header("📊 Reportes")
    periodo = st.selectbox("Selecciona el período", ["Semana actual", "Mes actual", "Año actual", "Últimos 30 días"], index=0)
    today = datetime.today().date()
    if periodo == "Semana actual":
        start, end = get_current_week_dates(settings.get('corte_semana', 'sábado'))
    elif periodo == "Mes actual":
        start = today.replace(day=1)
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    elif periodo == "Año actual":
        start = datetime(today.year, 1, 1).date()
        end = datetime(today.year, 12, 31).date()
    else:
        end = today
        start = end - timedelta(days=30)
    ingresos, cogs, ub, gastos, un = calc_kpis(start, end)
    st.subheader(f"Resumen del período: **{periodo}** ({start.strftime('%d/%m/%Y')} - {end.strftime('%d/%m/%Y')})")
    resumen_df = pd.DataFrame({"Concepto": ["💰 Ingresos", "📦 COGS", "📈 Utilidad Bruta", "💸 Gastos", "🏆 Utilidad Neta"], "Monto": [ingresos, cogs, ub, gastos, un]})
    st.dataframe(resumen_df.style.format({"Monto": "{:,.2f}"}), use_container_width=True, hide_index=True)
    st.subheader("🧾 Detalle por Producto")
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    sales = list(sales_col.find({"fecha": {"$gte": start_dt, "$lte": end_dt}}))
    sales_df = pd.DataFrame(sales)
    if not sales_df.empty:
        sales_df['cantidad'] = pd.to_numeric(sales_df.get('cantidad', 0), errors='coerce')
        sales_df['precio_unitario'] = pd.to_numeric(sales_df.get('precio_unitario', 0), errors='coerce')
        sales_df['costo_unitario'] = pd.to_numeric(sales_df.get('costo_unitario', 0), errors='coerce')
        products = list(products_col.find({}, {"nombre": 1}))
        detail = sales_df.merge(pd.DataFrame(products), left_on='product_id', right_on='nombre')
        detail['Ingresos'] = detail['cantidad'] * detail['precio_unitario']
        detail['COGS'] = detail['cantidad'] * detail['costo_unitario']
        detail['Utilidad'] = detail['Ingresos'] - detail['COGS']
        detalle_df = detail.groupby('nombre').agg({'cantidad': 'sum', 'Ingresos': 'sum', 'COGS': 'sum', 'Utilidad': 'sum'}).reset_index()
        detalle_df = detalle_df.rename(columns={'nombre': 'Producto', 'cantidad': 'Cantidad Vendida'})
        st.dataframe(detalle_df.style.format({"Ingresos": "{:,.2f}", "COGS": "{:,.2f}", "Utilidad": "{:,.2f}"}), use_container_width=True, hide_index=True)
    if st.button("📥 Exportar Reporte Completo a Excel", type="primary"):
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine='xlsxwriter') as writer:
            resumen_df.to_excel(writer, sheet_name="Estado de Resultados", index=False)
            detalle_df.to_excel(writer, sheet_name="Detalle por Producto", index=False)
        buffer.seek(0)
        st.download_button("✅ Descargar Reporte Completo.xlsx", buffer, f"Reporte_{periodo.replace(' ', '_')}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

elif page == "🗂️ Catálogo & Proveedores":
    st.header("Catálogo & Proveedores 🗂️")
    tabs = st.tabs(["Productos", "Proveedores", "Importar Catálogo"])
    with tabs[0]:
        st.subheader("Productos")
        products = list(products_col.find({}, {"_id": 0}))
        if products: st.table(pd.DataFrame(products))
        with st.form("nuevo_prod"):
            nombre = st.text_input("Nombre")
            cat = st.selectbox("Categoría", ["boli", "dulce"])
            unidad = st.text_input("Unidad", "pza")
            precio = st.number_input("Precio Venta", min_value=0.01, step=0.01)
            stock_min = st.number_input("Stock Mín.", min_value=0, step=1)
            emoji = st.text_input("Emoji (opcional)")
            color = st.color_picker("Color (opcional)")
            if st.form_submit_button("Agregar"):
                try:
                    products_col.insert_one({"nombre": nombre, "categoria": cat, "unidad": unidad, "precio_venta": precio, "activo": True, "stock_min": stock_min, "emoji": emoji, "color_hex": color, "costo_promedio": 0.0, "inventario": 0.0})
                    st.success("✅ Producto agregado!")
                    st.cache_data.clear()
                    st.rerun()
                except: st.error("❌ Ya existe un producto con ese nombre")
        with st.expander("🗑️ Eliminar Producto"):
            prod_del = st.selectbox("Producto a eliminar", [p["nombre"] for p in products], key="prod_del_cat")
            if st.button("Eliminar Producto", type="primary"):
                sales_col.delete_many({"product_id": prod_del})
                batches_col.delete_many({"product_id": prod_del})
                products_col.delete_one({"nombre": prod_del})
                st.success("Producto y registros asociados eliminados")
                st.cache_data.clear()
                st.rerun()
    with tabs[1]:
        st.subheader("Proveedores")
        suppliers = list(suppliers_col.find({}, {"_id": 0}))
        if suppliers: st.table(pd.DataFrame(suppliers))
        with st.form("nuevo_supp"):
            nombre = st.text_input("Nombre")
            contacto = st.text_input("Contacto")
            notas = st.text_input("Notas")
            if st.form_submit_button("Agregar"):
                try:
                    suppliers_col.insert_one({"nombre": nombre, "contacto": contacto, "notas": notas})
                    st.success("✅ Proveedor agregado!")
                    st.cache_data.clear()
                    st.rerun()
                except: st.error("❌ Ya existe un proveedor con ese nombre")
        with st.expander("🗑️ Eliminar Proveedor"):
            supp_del = st.selectbox("Proveedor a eliminar", [s["nombre"] for s in suppliers], key="supp_del")
            if st.button("Eliminar Proveedor", type="primary"):
                batches_col.delete_many({"proveedor_id": supp_del})
                suppliers_col.delete_one({"nombre": supp_del})
                st.success("Proveedor y compras asociadas eliminados")
                st.cache_data.clear()
                st.rerun()
    with tabs[2]:
        uploaded = st.file_uploader("Importar CSV/Excel", type=['csv', 'xlsx'])
        if uploaded:
            df = pd.read_csv(uploaded) if uploaded.name.endswith('csv') else pd.read_excel(uploaded)
            for _, row in df.iterrows():
                try:
                    products_col.insert_one({"nombre": row['nombre'], "categoria": row['categoria'], "unidad": "pza", "precio_venta": float(row['precio_venta']), "stock_min": int(row['stock_min']), "activo": True, "costo_promedio": 0.0, "inventario": 0.0})
                except: continue
            st.success("✅ Catálogo importado!")
            st.cache_data.clear()
            st.rerun()

elif page == "⚙️ Configuración":
    st.header("Configuración ⚙️")
    current = load_settings()
    with st.form("config_form"):
        brand_color = st.color_picker("Color de Marca", current.get('brand_color', '#FF69B4'))
        accent_color = st.color_picker("Color de Acento", current.get('accent_color', '#FFD700'))
        logo = st.file_uploader("Actualizar Logo", type=['png', 'jpg'])
        corte = st.selectbox("Día de Corte", ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'], index=['lunes','martes','miércoles','jueves','viernes','sábado','domingo'].index(current.get('corte_semana', 'sábado')))
        margen = st.number_input("Margen Objetivo (%)", min_value=0.0, max_value=1.0, value=float(current.get('margen_objetivo', 0.4)))
        pin_new = st.text_input("Establecer/Actualizar PIN (deja vacío para no cambiar)", type="password")
        if st.form_submit_button("Guardar Configuración"):
            new_settings = current.copy()
            new_settings['brand_color'] = brand_color
            new_settings['accent_color'] = accent_color
            new_settings['corte_semana'] = corte
            new_settings['margen_objetivo'] = str(margen)
            if logo:
                with open('logo.png', 'wb') as f: f.write(logo.getbuffer())
                new_settings['logo_path'] = 'logo.png'
            if pin_new:
                new_settings['pin_hash'] = hashlib.sha256(pin_new.encode()).hexdigest()
            save_settings(new_settings)
            st.success("✅ Configuración actualizada! Reinicia la app para ver cambios.")

#st.success("✅ ¡App actualizada con nueva lógica de costo promedio + inventario almacenado!")