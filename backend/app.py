# from flask import Flask, render_template, jsonify, request
# import osmnx as ox
# import networkx as nx
# import geopandas as gpd
# import os
# import pickle
# import pandas as pd

# app = Flask(__name__, template_folder='../frontend/templates')

# # --- Cache Invalidation ---
# # Incrementing the version to ensure a clean data reload with the new logic.
# CACHE_VERSION = "v8-final-fix" 
# version_file = "cache_version.txt"
# graph_cache = "delhi_graph.pkl"
# stops_cache = "delhi_bus_stops.geojson"
# pois_cache = "delhi_pois.geojson"

# def clear_cache():
#     """Deletes all known cache files."""
#     print("Cache version is old or missing. Deleting old cache files...")
#     for f in [graph_cache, stops_cache, pois_cache, version_file]:
#         if os.path.exists(f):
#             os.remove(f)

# try:
#     with open(version_file, 'r') as f:
#         current_version = f.read()
#     if current_version != CACHE_VERSION:
#         clear_cache()
# except FileNotFoundError:
#     clear_cache()

# # --- Data Loading ---
# # We now load data using a consistent integer-based index.
# if os.path.exists(graph_cache) and os.path.exists(stops_cache) and os.path.exists(pois_cache):
#     print("Loading data from cache...")
#     with open(graph_cache, 'rb') as f:
#         G = pickle.load(f) 
#     # Load the GeoJSONs directly. They will have a default 0-based integer index.
#     bus_stops = gpd.read_file(stops_cache)
#     pois = gpd.read_file(pois_cache)
#     print("Data loaded from cache successfully.")
# else:
#     print("Cache not found. Downloading new data... (This may take a few minutes)")
#     G = ox.graph_from_place("Delhi, India", network_type="drive")
    
#     # Download features. OSMnx returns them with 'osmid' as the index by default.
#     bus_stops_raw = ox.features_from_place("Delhi, India", tags={"highway": "bus_stop"})
#     tags = {"amenity": ["hospital", "college", "university"], "shop": "mall", "railway": "station"}
#     pois_raw = ox.features_from_place("Delhi, India", tags=tags)

#     # CRITICAL FIX: Reset index immediately to make 'osmid' a column and use a 0-based index.
#     bus_stops = bus_stops_raw.reset_index()
#     pois = pois_raw.reset_index()

#     # --- Pre-calculate Hybrid Weights for Automated Routing ---
#     print("Pre-calculating hybrid weights for routing...")
#     # Combine geometries for attractor calculation
#     attractors = gpd.GeoDataFrame(pd.concat([
#         bus_stops[['geometry']],
#         pois[['geometry']]
#     ], ignore_index=True))
#     attractors_sindex = attractors.sindex
#     influence_radius = 200 # meters
    
#     for u, v, data in G.edges(data=True):
#         if 'geometry' not in data:
#             # Assign a high default weight if no geometry
#             data['hybrid_weight'] = data.get('length', 1000) * 10 
#             continue
        
#         edge_geom = data['geometry']
#         # Find nearby attractors efficiently using spatial index
#         possible_matches_index = list(attractors_sindex.intersection(edge_geom.buffer(influence_radius).bounds))
        
#         attractor_bonus = 1
#         if possible_matches_index:
#             precise_matches = attractors.iloc[possible_matches_index]
#             # Count how many attractors are actually close to the edge
#             num_nearby_attractors = len(precise_matches[precise_matches.intersects(edge_geom.buffer(influence_radius))])
#             attractor_bonus = 1 + num_nearby_attractors
        
#         # The more attractors, the lower the weight (making the edge more desirable)
#         data['hybrid_weight'] = data['length'] / attractor_bonus

#     print("Hybrid weights calculated. Saving data to cache...")
#     with open(graph_cache, 'wb') as f:
#         pickle.dump(G, f)
    
#     # Save to GeoJSON with the default integer index. 'osmid' is just a column.
#     bus_stops.to_file(stops_cache, driver='GeoJSON')
#     pois.to_file(pois_cache, driver='GeoJSON')
    
#     with open(version_file, 'w') as f:
#         f.write(CACHE_VERSION)
#     print("Pre-calculation step completed.")

# # --- API Endpoints ---
# @app.route('/')
# def index():
#     """Render the main map interface."""
#     return render_template('index.html')

# @app.route('/api/data')
# def get_data():
#     """
#     Provide the frontend with all the necessary initial data.
#     The GeoDataFrames (pois, bus_stops) now have a simple 0-based index.
#     The 'id' field used by the frontend will correspond to this index.
#     """
#     # Add the 0-based index as a new 'id' column for the frontend to use.
#     pois_serializable = pois.copy()
#     pois_serializable['id'] = pois_serializable.index
    
#     bus_stops_serializable = bus_stops.copy()
#     bus_stops_serializable['id'] = bus_stops_serializable.index

#     # Convert potential non-serializable columns to string
#     for df in [bus_stops_serializable, pois_serializable]:
#         for col in df.columns:
#             if df[col].dtype.name.startswith('datetime'):
#                 df[col] = df[col].astype(str)

#     # Convert to GeoJSON string representation
#     bus_stops_geojson = bus_stops_serializable.to_json()
#     pois_geojson = pois_serializable.to_json()
    
#     return jsonify({
#         "bus_stops": bus_stops_geojson,
#         "pois": pois_geojson
#     })

# @app.route('/api/generate_route', methods=['POST'])
# def generate_route():
#     """Generates a suggested route based on start and end POI IDs (which are integer indices)."""
#     data = request.get_json()
#     try:
#         start_poi_id = int(data['start_poi_id'])
#         end_poi_id = int(data['end_poi_id'])
#     except (ValueError, TypeError):
#         return jsonify({"error": "Invalid POI ID provided."}), 400

#     # CRITICAL FIX: Use .iloc[] to select rows by their integer position (index).
#     try:
#         start_poi = pois.iloc[start_poi_id]
#         end_poi = pois.iloc[end_poi_id]
#     except IndexError:
#         return jsonify({"error": "POI ID out of bounds."}), 400

#     start_coords = (start_poi.geometry.y, start_poi.geometry.x)
#     end_coords = (end_poi.geometry.y, end_poi.geometry.x)

#     # Find the nearest nodes in the graph to the POI coordinates
#     start_node = ox.distance.nearest_nodes(G, start_coords[1], start_coords[0])
#     end_node = ox.distance.nearest_nodes(G, end_coords[1], end_coords[0])

#     # Find the shortest path using our new "hybrid_weight"
#     try:
#         route_nodes = nx.shortest_path(G, start_node, end_node, weight='hybrid_weight')
#         route_coords = [[G.nodes[n]['y'], G.nodes[n]['x']] for n in route_nodes]

#         # Calculate total route distance (meters)
#         total_distance = 0.0
#         for i in range(len(route_nodes) - 1):
#             u = route_nodes[i]
#             v = route_nodes[i+1]
#             edge_data = G.get_edge_data(u, v)
#             if edge_data:
#                 # If multiple edges, pick the first
#                 if isinstance(edge_data, dict):
#                     edge = list(edge_data.values())[0]
#                 else:
#                     edge = edge_data
#                 total_distance += edge.get('length', 0)

#         # Convert meters to kilometers
#         total_distance_km = total_distance / 1000.0

#         # Travel time calculation
#         avg_speed_kmh = 20.0  # km/h
#         dwell_time_per_stop_sec = 30  # seconds
#         num_stops = len(route_nodes)
#         # Time spent moving (hours)
#         moving_time_hr = total_distance_km / avg_speed_kmh if avg_speed_kmh > 0 else 0
#         moving_time_sec = moving_time_hr * 3600
#         # Time spent at stops (seconds)
#         dwell_time_total_sec = num_stops * dwell_time_per_stop_sec
#         # Total travel time (seconds)
#         total_travel_time_sec = moving_time_sec + dwell_time_total_sec

#         # Format travel time as minutes:seconds
#         minutes = int(total_travel_time_sec // 60)
#         seconds = int(total_travel_time_sec % 60)
#         travel_time_str = f"{minutes} min {seconds} sec"

#         return jsonify({
#             "route_coords": route_coords,
#             "distance_km": round(total_distance_km, 2),
#             "num_stops": num_stops,
#             "travel_time": travel_time_str
#         })
#     except nx.NetworkXNoPath:
#         return jsonify({"error": "No path could be found between the selected points."}), 400


# if __name__ == '__main__':
#     app.run(debug=True)


from flask import Flask, render_template, jsonify, request
import osmnx as ox
import networkx as nx
import geopandas as gpd
import os
import pickle
import pandas as pd
from datetime import datetime, timedelta

app = Flask(__name__, template_folder='../frontend/templates')

# --- Cache Invalidation ---
CACHE_VERSION = "v8-final-fix"
version_file = "cache_version.txt"
graph_cache = "delhi_graph.pkl"
stops_cache = "delhi_bus_stops.geojson"
pois_cache = "delhi_pois.geojson"

def clear_cache():
    """Deletes all known cache files."""
    print("Cache version is old or missing. Deleting old cache files...")
    for f in [graph_cache, stops_cache, pois_cache, version_file]:
        if os.path.exists(f):
            os.remove(f)

try:
    with open(version_file, 'r') as f:
        current_version = f.read()
    if current_version != CACHE_VERSION:
        clear_cache()
except FileNotFoundError:
    clear_cache()

# --- Data Loading ---
if os.path.exists(graph_cache) and os.path.exists(stops_cache) and os.path.exists(pois_cache):
    print("Loading data from cache...")
    with open(graph_cache, 'rb') as f:
        G = pickle.load(f)
    bus_stops = gpd.read_file(stops_cache)
    pois = gpd.read_file(pois_cache)
    print("Data loaded from cache successfully.")
else:
    print("Cache not found. Downloading new data... (This may take a few minutes)")
    G = ox.graph_from_place("Delhi, India", network_type="drive")
    bus_stops_raw = ox.features_from_place("Delhi, India", tags={"highway": "bus_stop"})
    tags = {"amenity": ["hospital", "college", "university"], "shop": "mall", "railway": "station"}
    pois_raw = ox.features_from_place("Delhi, India", tags=tags)
    bus_stops = bus_stops_raw.reset_index()
    pois = pois_raw.reset_index()
    print("Pre-calculating hybrid weights for routing...")
    attractors = gpd.GeoDataFrame(pd.concat([
        bus_stops[['geometry']],
        pois[['geometry']]
    ], ignore_index=True))
    attractors_sindex = attractors.sindex
    influence_radius = 200 # meters
    for u, v, data in G.edges(data=True):
        if 'geometry' not in data:
            data['hybrid_weight'] = data.get('length', 1000) * 10
            continue
        edge_geom = data['geometry']
        possible_matches_index = list(attractors_sindex.intersection(edge_geom.buffer(influence_radius).bounds))
        attractor_bonus = 1
        if possible_matches_index:
            precise_matches = attractors.iloc[possible_matches_index]
            num_nearby_attractors = len(precise_matches[precise_matches.intersects(edge_geom.buffer(influence_radius))])
            attractor_bonus = 1 + num_nearby_attractors
        data['hybrid_weight'] = data['length'] / attractor_bonus
    print("Hybrid weights calculated. Saving data to cache...")
    with open(graph_cache, 'wb') as f:
        pickle.dump(G, f)
    bus_stops.to_file(stops_cache, driver='GeoJSON')
    pois.to_file(pois_cache, driver='GeoJSON')
    with open(version_file, 'w') as f:
        f.write(CACHE_VERSION)
    print("Pre-calculation step completed.")

# --- Bus Allocation Data ---
buses = []
bus_id_counter = 1

# Predefined routes: Use first few POIs as start/end for demo
predefined_routes = []
for i in range(min(5, len(pois))):
    start_poi_id = i
    end_poi_id = (i + 1) % len(pois)
    predefined_routes.append({
        "route_id": i,
        "start_poi_id": start_poi_id,
        "end_poi_id": end_poi_id
    })

# --- API Endpoints ---
@app.route('/')
def index():
    """Render the main map interface."""
    return render_template('index.html')

@app.route('/api/data')
def get_data():
    """Provide the frontend with all the necessary initial data."""
    pois_serializable = pois.copy()
    pois_serializable['id'] = pois_serializable.index
    bus_stops_serializable = bus_stops.copy()
    bus_stops_serializable['id'] = bus_stops_serializable.index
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
    """Generates a suggested route based on start and end POI IDs (which are integer indices)."""
    data = request.get_json()
    try:
        start_poi_id = int(data['start_poi_id'])
        end_poi_id = int(data['end_poi_id'])
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid POI ID provided."}), 400
    try:
        start_poi = pois.iloc[start_poi_id]
        end_poi = pois.iloc[end_poi_id]
    except IndexError:
        return jsonify({"error": "POI ID out of bounds."}), 400
    start_coords = (start_poi.geometry.y, start_poi.geometry.x)
    end_coords = (end_poi.geometry.y, end_poi.geometry.x)
    start_node = ox.distance.nearest_nodes(G, start_coords[1], start_coords[0])
    end_node = ox.distance.nearest_nodes(G, end_coords[1], end_coords[0])
    try:
        route_nodes = nx.shortest_path(G, start_node, end_node, weight='hybrid_weight')
        route_coords = [[G.nodes[n]['y'], G.nodes[n]['x']] for n in route_nodes]
        total_distance = 0.0
        for i in range(len(route_nodes) - 1):
            u = route_nodes[i]
            v = route_nodes[i+1]
            edge_data = G.get_edge_data(u, v)
            if edge_data:
                if isinstance(edge_data, dict):
                    edge = list(edge_data.values())[0]
                else:
                    edge = edge_data
                total_distance += edge.get('length', 0)
        total_distance_km = total_distance / 1000.0
        avg_speed_kmh = 20.0
        dwell_time_per_stop_sec = 30
        num_stops = len(route_nodes)
        moving_time_hr = total_distance_km / avg_speed_kmh if avg_speed_kmh > 0 else 0
        moving_time_sec = moving_time_hr * 3600
        dwell_time_total_sec = num_stops * dwell_time_per_stop_sec
        total_travel_time_sec = moving_time_sec + dwell_time_total_sec
        minutes = int(total_travel_time_sec // 60)
        seconds = int(total_travel_time_sec % 60)
        travel_time_str = f"{minutes} min {seconds} sec"
        return jsonify({
            "route_coords": route_coords,
            "distance_km": round(total_distance_km, 2),
            "num_stops": num_stops,
            "travel_time": travel_time_str
        })
    except nx.NetworkXNoPath:
        return jsonify({"error": "No path could be found between the selected points."}), 400

@app.route('/api/add_buses', methods=['POST'])
def add_buses():
    """
    Add new buses and allocate them efficiently to routes and times.
    Expects: { "num_buses": 20 }
    """
    global bus_id_counter
    data = request.get_json()
    num_buses = int(data.get('num_buses', 0))
    if num_buses <= 0:
        return jsonify({"error": "Invalid number of buses."}), 400
    buses_added = []
    start_time = datetime.now().replace(second=0, microsecond=0)
    interval = timedelta(minutes=10)  # 10 min between departures
    for i in range(num_buses):
        route = predefined_routes[i % len(predefined_routes)]
        departure_time = start_time + (i // len(predefined_routes)) * interval
        bus = {
            "bus_id": bus_id_counter,
            "route_id": route["route_id"],
            "start_poi_id": route["start_poi_id"],
            "end_poi_id": route["end_poi_id"],
            "departure_time": departure_time.strftime("%H:%M"),
        }
        buses.append(bus)
        buses_added.append(bus)
        bus_id_counter += 1
    return jsonify({"buses_added": buses_added})

@app.route('/api/buses', methods=['GET'])
def get_buses():
    """Return all bus allocations."""
    return jsonify({"buses": buses})

if __name__ == '__main__':
    app.run(debug=True)