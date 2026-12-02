# Lookup-retry routing rule

20 questions (4 name places not in the data). Cheap model with the current understand prompt; heavy model only where the cheap name is unknown.

- cheap model's name resolved: 15/20
- rule fired (cheap name unknown): 4
- heavy re-plan resolved a name the question means: 0
- fired on a name not in the data (wasted heavy call): 4

| question | means | cheap where | status | heavy where | status |
|---|---|---|---|---|---|
| ramen near Kotti | Kottbusser Tor | `{"near": "Kottbusser Tor", "radius_m": 800}` | ok Kottbusser Tor (station) | `` |   |
| bars around Schlesi | Schlesisches Tor | `{"near": "Schlesisches Tor", "radius_m": 1000}` | ok Schlesisches Tor (station) | `` |   |
| coffee near Görli | Görlitzer Bahnhof | `{"near": "Görlitzer Bahnhof", "radius_m": 800}` | ok Görlitzer Bahnhof (station) | `` |   |
| food near the Hbf | Hauptbahnhof | `{"near": "Hauptbahnhof", "radius_m": 800}` | ambiguous  | `` |   |
| pizza near Alex | Alexanderplatz | `{"near": "Alexanderplatz", "radius_m": 800}` | ok Alexanderplatz (station) | `` |   |
| Döner am Kottbusser Damm | Kottbusser Damm | `{"near": "Kottbusser Damm", "radius_m": 800}` | ok Kottbusser Damm (street) | `` |   |
| Café am Hackeschen Markt | Hackescher Markt | `{"near": "Hackescher Markt", "radius_m": 800}` | ok Hackescher Markt (station) | `` |   |
| Kneipe an der Warschauer | Warschauer Straße | `{"near": "Warschauer Straße", "radius_m": 800}` | ok Warschauer Straße (station) | `` |   |
| brunch near Zoo station | Zoologischer Garten | `{"near": "Zoologischer Garten", "radius_m": 800}` | ok Zoologischer Garten (station) | `` |   |
| bar near Rosenthaler Platz | Rosenthaler Platz | `{"near": "Rosenthaler Platz", "radius_m": 800}` | ok Rosenthaler Platz (station) | `` |   |
| ice cream near Schönhauser Allee | Schönhauser Allee | `{"near": "Schönhauser Allee", "radius_m": 800}` | ok Schönhauser Allee (station) | `` |   |
| cafe near Hermanplatz | Hermannplatz | `{"near": "Hermannplatz", "radius_m": 800}` | ok Hermannplatz (station) | `` |   |
| sushi near Alexanderplaz | Alexanderplatz | `{"near": "Alexanderplatz", "radius_m": 800}` | ok Alexanderplatz (station) | `` |   |
| beer near Ostkreutz | Ostkreuz | `{"near": "Ostkreuz", "radius_m": 800}` | ok Ostkreuz (station) | `` |   |
| lunch on the Ku'damm | Kurfürstendamm | `{"near": "Kurfürstendamm", "radius_m": 800}` | ok Kurfürstendamm (station) | `` |   |
| Frühstück am Südstern | Südstern | `{"near": "Südstern", "radius_m": 800}` | ok Südstern (station) | `` |   |
| ice cream near Boxhagener Platz | (not in data) | `{"near": "Boxhagener Platz", "radius_m": 800}` | unknown  | `` | error ClientError  |
| cafe near Kollwitzplatz | (not in data) | `{"near": "Kollwitzplatz", "radius_m": 800}` | unknown  | `` | error ClientError  |
| bar near Mauerpark | (not in data) | `{"near": "Mauerpark", "radius_m": 800}` | unknown  | `` | error ClientError  |
| coffee near Tempelhofer Feld | (not in data) | `{"near": "Tempelhofer Feld", "radius_m": 800}` | unknown  | `` | error ClientError  |
