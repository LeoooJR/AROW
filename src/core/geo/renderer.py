from pathlib import Path
from typing import Final, Self, cast

import folium
from arow_contract.reference import milestone_visibility_class_for_position
from folium.plugins import Fullscreen, MarkerCluster, MousePosition, Search
from folium.utilities import JsCode
from loguru import logger

from application_paths import MAP_CACHE_SUFFIX
from core.geo.bridge import (
    WEB_CHANNEL_INIT_JS,
    WEB_CHANNEL_SCRIPT_SRC,
    on_marker_clicked_js_code,
)
from core.geo.datasets import DatasetManager
from core.geo.icons import Icons
from core.geo.reference_data import open_reference, railway_geometry

LOW_ZOOM = 10
MEDIUM_ZOOM = 14


class MapRenderer:
    """Render AROW railway datasets as an interactive Folium map."""

    DEFAULT_LATITUDE: Final[float] = 46.232193

    DEFAULT_LONGITUDE: Final[float] = 2.209667

    CRS_FRANCE: Final[str] = "EPSG:2154"

    ZOOM_START: Final[int] = 6

    def __init__(self: Self) -> None:
        """Initialize the map, load packaged datasets, and create map layers."""
        # Canvas renderer reduces DOM load for many CircleMarkers (milestones).
        self.map = folium.Map(
            tiles="OpenStreetMap",
            location=(self.DEFAULT_LATITUDE, self.DEFAULT_LONGITUDE),
            zoom_start=self.ZOOM_START,
            prefer_canvas=True,
        )

        self._load_datasets()

        self._create_layers()

    def _load_datasets(self: Self) -> None:
        """Prepare the railway layers and milestone densities that the browser will display."""
        self.stations_geodataset = DatasetManager.read("gares-de-voyageurs")
        self.railways_geodataset = railway_geometry()

        with open_reference() as repository:
            names = {
                line.code: line.name for line in repository.load_searchable_railways()
            }
            whole_kilometre = milestone_visibility_class_for_position(1_000)
            points = repository.find_visible_milestones(
                (-180, -90, 180, 90), [whole_kilometre]
            )

        low: list[dict] = []
        medium: list[dict] = []
        for point in points:
            feature = point.to_geojson()
            feature["properties"]["ligne"] = names[point.line_code]
            (low if point.position_meters % 10_000 == 0 else medium).append(feature)

        self._kilometric_points_on_low_zoom_for_map = {
            "type": "FeatureCollection",
            "features": low,
        }
        self._kilometric_points_on_medium_zoom_for_map = {
            "type": "FeatureCollection",
            "features": medium,
        }
        logger.debug(
            "Map milestone layers built",
            low_zoom_rows=len(low),
            medium_zoom_rows=len(medium),
        )

    def _create_layers(self: Self) -> None:
        """Build the browser map with independent search and visibility controls for each dataset."""
        DEFAULT_LIGNE_COLOR = "#94a3b8"  # unknown – light slate
        SEARCH_LIGNE_COLOR = "#f97316"

        TYPE_LIGNE_COLOR = {
            "Ligne proprement dite": "#1e3a5f",  # main line – dark blue
            "Raccordement": "#64748b",  # siding/connection – slate
            "Voie-mère d'embranchement": "#059669",  # branch – emerald
            "Voie de desserte de voies ferrées de port": "#b45309",  # port access – amber
        }

        STATION_ON_EACH_FEATURE = JsCode("""
        function(f, l) {
            var p = f.properties || {};
            var nom = p.nom != null ? String(p.nom) : '';
            l.bindTooltip(nom);
            var html = '<b>Nom</b>: ' + nom + '<br><b>Libelle</b>: ' + (p.libellecourt != null ? String(p.libellecourt) : '') + '<br><b>Code UIC</b>: ' + (p.codes_uic != null ? String(p.codes_uic) : '');
            l.bindPopup(html, { maxWidth: 250 });
        }
        """)

        cast(folium.Figure, self.map.get_root()).header.add_child(
            WEB_CHANNEL_SCRIPT_SRC, name="web_channel_script"
        )
        cast(folium.Figure, self.map.get_root()).script.add_child(
            WEB_CHANNEL_INIT_JS, name="web_channel_init"
        )

        stations_cluster = MarkerCluster(name="Train Stations").add_to(self.map)

        stations_layer = folium.GeoJson(
            self.stations_geodataset,
            name="Train Stations",
            zoom_on_click=True,
            marker=folium.Marker(icon=Icons.STATION.value),
            on_each_feature=STATION_ON_EACH_FEATURE,
            style_function=lambda feature: {
                "fillColor": "#3388ff",
                "fillOpacity": 0.6,
                "color": "#3388ff",
                "weight": 2,
            },
            highlight_function=lambda feature: {
                "fillColor": "#3388ff",
                "fillOpacity": 0.9,
                "color": "#2266cc",
                "weight": 3,
            },
        )

        stations_search = Search(
            layer=stations_cluster,
            geom_type="Point",
            position="topleft",
            placeholder="Search for a station",
            search_zoom=13,
            collapsed=True,
            search_label="nom",
            color="#2266cc",
            weight=3,
            fillOpacity=0.9,
        )

        stations_search.add_to(self.map)

        stations_layer.add_to(stations_cluster)

        railways_features_group = folium.FeatureGroup(
            name="Railway Features", control=True
        )
        railways_features_group_name: str = railways_features_group.get_name()

        self.map.add_child(railways_features_group)

        def ligne_style(feature: dict[str, dict[str, str]]) -> dict[str, str | float]:
            """Preserve the visual distinction between railway types at rest."""
            t = feature.get("properties", {}).get("type_ligne") or ""
            color = TYPE_LIGNE_COLOR.get(t, DEFAULT_LIGNE_COLOR)
            return {"color": color, "weight": 2.5, "opacity": 0.85}

        def ligne_highlight(
            feature: dict[str, dict[str, str]],
        ) -> dict[str, str | float]:
            """Emphasize the hovered railway without obscuring its type."""
            t = feature.get("properties", {}).get("type_ligne") or ""
            color = TYPE_LIGNE_COLOR.get(t, DEFAULT_LIGNE_COLOR)
            return {"color": color, "weight": 4, "opacity": 1}

        railways_layer = folium.GeoJson(
            self.railways_geodataset,
            name="Lignes",
            zoom_on_click=True,
            style_function=ligne_style,
            highlight_function=ligne_highlight,
            popup_keep_highlighted=True,
            tooltip=folium.GeoJsonTooltip(
                fields=["lib_ligne", "type_ligne"], aliases=["Ligne", "Type"]
            ),
            popup=folium.GeoJsonPopup(
                fields=["lib_ligne", "code_ligne", "type_ligne"],
                aliases=["Ligne", "Code", "Type"],
            ),
        )

        railways_search = Search(
            layer=railways_layer,
            geom_type="Line",
            position="topleft",
            placeholder="Search for a railway",
            search_zoom=9,
            collapsed=True,
            search_label="lib_ligne",
            color=SEARCH_LIGNE_COLOR,
            weight=4,
            opacity=1,
        )

        railways_search.add_to(self.map)

        railways_layer.add_to(railways_features_group)

        kilometric_points_on_low_zoom_layer = folium.GeoJson(
            self._kilometric_points_on_low_zoom_for_map,
            name="MilestonesOnLowZoom",
            zoom_on_click=True,
            marker=folium.CircleMarker(
                radius=4,
                fill=True,
                fill_color="#ea580c",
                fill_opacity=0.9,
                color="#c2410c",
                weight=2,
            ),
            style_function=lambda f: {
                "fillColor": "#ea580c",
                "fillOpacity": 0.9,
                "color": "#c2410c",
                "weight": 2,
            },
            highlight_function=lambda f: {
                "fillColor": "#f97316",
                "fillOpacity": 1,
                "color": "#9a3412",
                "weight": 3,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["label", "ligne"],
                aliases=["PK", "Ligne"],
            ),
            popup=folium.GeoJsonPopup(
                fields=["label", "ligne"],
                aliases=["PK", "Ligne"],
            ),
            popup_keep_highlighted=True,
            control=False,
            show=False,
        )

        kilometric_points_on_low_zoom_layer.add_to(railways_features_group)

        kilometric_points_on_medium_zoom_layer = folium.GeoJson(
            self._kilometric_points_on_medium_zoom_for_map,
            name="MilestonesOnMediumZoom",
            zoom_on_click=True,
            marker=folium.CircleMarker(
                radius=4,
                fill=True,
                fill_color="#ea580c",
                fill_opacity=0.9,
                color="#c2410c",
                weight=2,
            ),
            style_function=lambda f: {
                "fillColor": "#ea580c",
                "fillOpacity": 0.9,
                "color": "#c2410c",
                "weight": 2,
            },
            highlight_function=lambda f: {
                "fillColor": "#f97316",
                "fillOpacity": 1,
                "color": "#9a3412",
                "weight": 3,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["label", "ligne"],
                aliases=["PK", "Ligne"],
            ),
            popup=folium.GeoJsonPopup(
                fields=["label", "ligne"],
                aliases=["PK", "Ligne"],
            ),
            popup_keep_highlighted=True,
            control=False,
            show=False,
        )

        kilometric_points_on_medium_zoom_layer.add_to(railways_features_group)

        cast(folium.Figure, self.map.get_root()).script.add_child(folium.Element(f"""
        (function() {{
        var mapName = "{self.map.get_name()}";
        var milestonesLowZoomLayerName = "{kilometric_points_on_low_zoom_layer.get_name()}";
        var milestonesMediumZoomLayerName = "{kilometric_points_on_medium_zoom_layer.get_name()}";
        var railwaysLayerName = "{railways_layer.get_name()}";
        var railwaysFeaturesGroupName = "{railways_features_group_name}";
        var lowZoomThreshold = {LOW_ZOOM};
        var mediumZoomThreshold = {MEDIUM_ZOOM};

        function waitReady(tryCount) {{
            tryCount = tryCount || 0;

            var map = window[mapName];
            var milestonesLowZoomLayer = window[milestonesLowZoomLayerName];
            var milestonesMediumZoomLayer = window[milestonesMediumZoomLayerName];
            var railwaysLayer = window[railwaysLayerName];
            var railwaysFeaturesGroup = window[railwaysFeaturesGroupName];

            var mapOk = map && typeof map.getZoom === "function" && typeof map.on === "function";
            var milestonesLowZoomLayerOk = milestonesLowZoomLayer && typeof milestonesLowZoomLayer.addTo === "function" && typeof milestonesLowZoomLayer.remove === "function";
            var milestonesMediumZoomLayerOk = milestonesMediumZoomLayer && typeof milestonesMediumZoomLayer.addTo === "function" && typeof milestonesMediumZoomLayer.remove === "function";
            var railwaysLayerOk = railwaysLayer && typeof railwaysLayer.addTo === "function" && typeof railwaysLayer.remove === "function";
            var railwaysFeaturesGroupOk = railwaysFeaturesGroup && typeof railwaysFeaturesGroup.addTo === "function" && typeof railwaysFeaturesGroup.remove === "function";

            if (!(mapOk && milestonesLowZoomLayerOk && milestonesMediumZoomLayerOk && railwaysLayerOk && railwaysFeaturesGroupOk)) {{
                if (tryCount < 80) return setTimeout(function() {{ waitReady(tryCount + 1); }}, 100);
                console.warn("[milestones visibility] mapOk=", mapOk, "milestonesLowZoomLayerOk=", milestonesLowZoomLayerOk, "milestonesMediumZoomLayerOk=", milestonesMediumZoomLayerOk, "railwaysLayerOk=", railwaysLayerOk,
                    "map=", map,
                    "milestonesLowZoomLayer=", milestonesLowZoomLayer,
                    "milestonesMediumZoomLayer=", milestonesMediumZoomLayer,
                    "railwaysLayer=", railwaysLayer,
                    "railwaysFeaturesGroup=", railwaysFeaturesGroup);
                return;
            }}

            var prevZoom = null;
            var prevRailwaysLayer = null;
            var prevRailwaysFeaturesGroup = null;

            function updateLayerVisibility() {{
                var railwaysVisible = map.hasLayer(railwaysLayer);
                var railwaysFeaturesGroupVisible = map.hasLayer(railwaysFeaturesGroup);
                var z = map.getZoom();

                // Only proceed if state has changed (optimization)
                if (prevZoom === z && prevRailwaysLayer === railwaysVisible && prevRailwaysFeaturesGroup === railwaysFeaturesGroupVisible) return;
                prevZoom = z;
                prevRailwaysLayer = railwaysVisible;
                prevRailwaysFeaturesGroup = railwaysFeaturesGroupVisible;

                if (railwaysVisible && railwaysFeaturesGroupVisible) {{
                    if (z >= lowZoomThreshold) {{
                        if (!map.hasLayer(milestonesLowZoomLayer)) milestonesLowZoomLayer.addTo(map);
                        if (z >= mediumZoomThreshold) {{
                            if (!map.hasLayer(milestonesMediumZoomLayer)) milestonesMediumZoomLayer.addTo(map);
                        }} else {{
                            if (map.hasLayer(milestonesMediumZoomLayer)) map.removeLayer(milestonesMediumZoomLayer);
                        }}
                    }} else {{
                        if (map.hasLayer(milestonesLowZoomLayer)) map.removeLayer(milestonesLowZoomLayer);
                        if (map.hasLayer(milestonesMediumZoomLayer)) map.removeLayer(milestonesMediumZoomLayer);
                    }}
                }} else {{
                    if (map.hasLayer(milestonesLowZoomLayer)) map.removeLayer(milestonesLowZoomLayer);
                    if (map.hasLayer(milestonesMediumZoomLayer)) map.removeLayer(milestonesMediumZoomLayer);
                }}
            }}

            // Initial check
            updateLayerVisibility();
            // Event listeners
            map.on("zoomend", updateLayerVisibility);
            map.on("overlayadd", function(e) {{
                if (e.layer === railwaysLayer) updateLayerVisibility();
                if (e.layer === railwaysFeaturesGroup) updateLayerVisibility();
            }});
            map.on("overlayremove", function(e) {{
                if (e.layer === railwaysLayer) updateLayerVisibility();
                if (e.layer === railwaysFeaturesGroup) updateLayerVisibility();
            }});
        }}

        waitReady();
        }})();
        """))

        Fullscreen(
            position="topright",
            title="Fullscreen",
            title_cancel="Exit",
            force_separate_button=True,
        ).add_to(self.map)

        MousePosition(
            position="bottomright",
            separator=" | ",
            prefix="",
            lat_formatter="function(num) {return 'Latitude: ' + num}",
            lng_formatter="function(num) {return 'Longitude: ' + num}",
        ).add_to(self.map)

        folium.LayerControl().add_to(self.map)

        cast(folium.Figure, self.map.get_root()).script.add_child(
            on_marker_clicked_js_code(kilometric_points_on_low_zoom_layer.get_name())
        )
        cast(folium.Figure, self.map.get_root()).script.add_child(
            on_marker_clicked_js_code(kilometric_points_on_medium_zoom_layer.get_name())
        )

    def to_html(self: Self, path: Path, prefix: str = "") -> Path:
        """Write the Folium map to disk and return the HTML file path."""
        output_dir = Path(path)
        output_dir.mkdir(parents=True, exist_ok=True)
        html_path = output_dir / f"{prefix}{MAP_CACHE_SUFFIX}"
        self.map.save(html_path)
        try:
            size_bytes = html_path.stat().st_size
        except OSError as e:
            logger.warning(
                "Map file was written but its size could not be read",
                path=str(html_path),
                error=str(e),
            )
        else:
            logger.debug(
                "Map file written",
                path=str(html_path),
                size_bytes=size_bytes,
            )
        return html_path
