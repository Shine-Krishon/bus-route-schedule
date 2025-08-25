from flask import Flask, render_template, jsonify, request
import osmnx as ox
import networkx as nx
import geopandas as gpd
import os
import pickle

app = Flask(__name__, template_folder='../frontend/templates')

# --- Cache Invalidation ---
CACHE_VERSION = "v5" # <-- Updated version
version_file = "cache_version.txt"
graph_cache = "delhi_graph.pkl"
stops_cache = "delhi_bus_stops.geojson"
pois_cache = "delhi_pois.geojson"

try:
    with open(version_file, 'r') as f:
        current_version = f.read()
except FileNotFoundError:
    current_version = None

if current_version != CACHE_VERSION:
    print("Cache version is old or missing. Deleting old cache files...")
    for f in [graph_cache, stops_cache, pois_cache, version_file]:
        if os.path.exists(f):
            os.remove(f)

# --- Data Loading (The Digital Sandbox) ---
# We will cache the data to avoid re-downloading it every time.
if os.path.exists(graph_cache) and os.path.exists(stops_cache) and os.path.exists(pois_cache):
    print("Loading data from cache...")
    with open(graph_cache, 'rb') as f:
        G = pickle.load(f)
    bus_stops = gpd.read_file(stops_cache).set_index('osmid')
    pois = gpd.read_file(pois_cache).set_index('osmid')
    print("Data loaded from cache successfully.")
else:
    print("Cache not found. Downloading new data... (This may take a few minutes)")
    # Get the road network for Delhi
    G = ox.graph_from_place("Delhi, India", network_type="drive")
    
    # Get bus stops and POIs. OSMnx returns them with 'osmid' as the index.
    bus_stops = ox.features_from_place("Delhi, India", tags={"highway": "bus_stop"})
    tags = {"amenity": ["hospital", "college", "university"], "shop": "mall", "railway": "station"}
    pois = ox.features_from_place("Delhi, India", tags=tags)
    
    # --- Pre-calculate Hybrid Weights for Automated Routing ---
    print("Pre-calculating hybrid weights for routing...")
    # Use the geometries directly from the dataframes (which have 'osmid' as index)
    attractors = gpd.GeoDataFrame(gpd.pd.concat([
        bus_stops[['geometry']],
        pois[['geometry']]
    ], ignore_index=True))
    attractors_sindex = attractors.sindex
    influence_radius = 200
    
    for u, v, data in G.edges(data=True):
        if 'geometry' not in data:
            data['hybrid_weight'] = data.get('length', 1000) * 10
            continue
        edge_geom = data['geometry']
        possible_matches_index = list(attractors_sindex.intersection(edge_geom.buffer(influence_radius).bounds))
        precise_matches = attractors.iloc[possible_matches_index]
        attractor_bonus = 1 + len(precise_matches[precise_matches.intersects(edge_geom.buffer(influence_radius))])
        data['hybrid_weight'] = data['length'] / attractor_bonus

    print("Hybrid weights calculated. Saving updated graph to cache...")
    with open(graph_cache, 'wb') as f:
        pickle.dump(G, f)
    
    # IMPORTANT: Reset index before saving to make 'osmid' a regular column in the file
    bus_stops.reset_index().to_file(stops_cache, driver='GeoJSON')
    pois.reset_index().to_file(pois_cache, driver='GeoJSON')
    
    with open(version_file, 'w') as f:
        f.write(CACHE_VERSION)
    print("Pre-calculation step completed.")

# --- API Endpoints ---
@app.route('/')
def index():
    """Render the main map interface."""
    return render_template('index.html')

@app.route('/api/data')
def get_data():
    """
    Provide the frontend with all the necessary initial data.
    This function handles potential non-serializable data types like Timestamps.
    """
    # Create copies and reset the index to make 'osmid' a regular column for JSON conversion
    bus_stops_serializable = bus_stops.reset_index()
    pois_serializable = pois.reset_index()

    # Convert datetime columns to string format
    for df in [bus_stops_serializable, pois_serializable]:
        for col in df.columns:
            if df[col].dtype.name.startswith('datetime'):
                df[col] = df[col].astype(str)

    bus_stops_geojson = bus_stops_serializable.to_json()
    pois_geojson = pois_serializable.to_json()
    
    return jsonify({
        "bus_stops": bus_stops_geojson,
        "pois": pois_geojson
    })

@app.route('/api/generate_route', methods=['POST'])
def generate_route():
    """Generates a suggested route based on start and end POIs."""
    data = request.get_json()
    start_poi_id = int(data['start_poi_id'])
    end_poi_id = int(data['end_poi_id'])

    # Find the start and end POI geometries using .loc on the index
    start_poi = pois.loc[start_poi_id]
    end_poi = pois.loc[end_poi_id]

    start_coords = (start_poi.geometry.y, start_poi.geometry.x)
    end_coords = (end_poi.geometry.y, end_poi.geometry.x)

    # Find the nearest nodes in the graph to the POI coordinates
    start_node = ox.distance.nearest_nodes(G, start_coords[1], start_coords[0])
    end_node = ox.distance.nearest_nodes(G, end_coords[1], end_coords[0])

    # Find the shortest path using our new "hybrid_weight"
    try:
        route_nodes = nx.shortest_path(G, start_node, end_node, weight='hybrid_weight')
        route_coords = [[G.nodes[n]['y'], G.nodes[n]['x']] for n in route_nodes]
        return jsonify(route_coords)
    except nx.NetworkXNoPath:
        return jsonify({"error": "No path could be found between the selected points."}), 400


if __name__ == '__main__':
    app.run(debug=True)
