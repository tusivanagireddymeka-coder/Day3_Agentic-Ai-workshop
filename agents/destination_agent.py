"""Agent 1: Destination Agent — AI Travel Destination Specialist."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from agents.agent_prompts import DESTINATION_AGENT_SYSTEM_PROMPT
from models.schemas import (
    DestinationAgentOutput,
    DestinationRecommendation,
    UserTravelRequest,
)
from services.llm_service import OllamaLLMService
from services.maps_service import MapsService, haversine_km
from services.weather_service import WeatherService


# Coordinates for common origin & destination hubs (used for accurate distance estimation when offline)
CITY_COORDS: Dict[str, Tuple[float, float]] = {
    "hyderabad": (17.3850, 78.4867),
    "guntur": (16.3067, 80.4365),
    "vijayawada": (16.5062, 80.6480),
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "chennai": (13.0827, 80.2707),
    "mumbai": (19.0760, 72.8777),
    "pune": (18.5204, 73.8567),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "kolkata": (22.5726, 88.3639),
    "visakhapatnam": (17.6868, 83.2185),
    "kochi": (9.9312, 76.2673),
    "goa": (15.2993, 74.1240),
    "araku valley": (18.3273, 82.8775),
    "horsley hills": (13.6512, 78.3972),
    "lambasingi": (17.8190, 82.4898),
    "coorg": (12.4244, 75.7382),
    "ooty": (11.4102, 76.6950),
    "munnar": (10.0889, 77.0595),
    "kodaikanal": (10.2381, 77.4892),
    "wayanad": (11.6854, 76.1320),
    "chikmagalur": (13.3161, 75.7720),
    "hampi": (15.3350, 76.4600),
    "pondicherry": (11.9416, 79.8083),
    "gokarna": (14.5479, 74.3188),
    "mysore": (12.2958, 76.6394),
    "varkala": (8.7379, 76.7163),
    "alleppey": (9.4981, 76.3388),
    "udaipur": (24.5854, 73.7125),
    "jaipur": (26.9124, 75.7873),
    "rishikesh": (30.0869, 78.2676),
    "manali": (32.2432, 77.1892),
    "shimla": (31.1048, 77.1734),
    "darjeeling": (27.0410, 88.2663),
    "srisailam": (16.0734, 78.8687),
    "nandi hills": (13.3702, 77.6835),
    "yelagiri": (12.5856, 78.6347),
    "yercaud": (11.7753, 78.2093),
}


DESTINATION_PROFILES: List[Dict[str, Any]] = [
    {
        "destination_name": "Goa",
        "state_or_region": "Goa, Western Coast",
        "tags": ["beach", "nightlife", "heritage", "coastal", "food", "relaxation", "adventure", "party", "sea"],
        "daily_base_pp": 2100,
        "ideal_days": 4,
        "description": "India's iconic coastal paradise blending golden Arabian Sea beaches, Portuguese-era churches in Old Goa, spice plantations, and vibrant shack dining.",
        "main_attractions": ["Baga & Calangute Beach", "Fort Aguada", "Basilica of Bom Jesus (Old Goa)", "Chapora Fort", "Anjuna Flea Market", "Dona Paula Viewpoint"],
        "hidden_gems": ["Divar Island Heritage Ferry", "Kakolem (Tiger) Beach", "Fontainhas Latin Quarter Walk"],
        "recommended_activities": ["Sunset beach walk", "Old Goa heritage circuit", "Mandovi river evening cruise", "Goan seafood & vindaloo tasting"],
        "seasons": {"winter": "Pleasant 21°C-32°C peak coastal weather (AI seasonal estimate).", "summer": "Warm & humid 27°C-35°C; lighter crowds (AI seasonal estimate).", "monsoon": "Lush green Western Ghats & showers; limited water sports (AI seasonal estimate)."},
    },
    {
        "destination_name": "Araku Valley",
        "state_or_region": "Andhra Pradesh, Eastern Ghats",
        "tags": ["hill station", "hill stations", "hills", "nature", "coffee", "budget", "waterfall", "mountains", "scenic"],
        "daily_base_pp": 1350,
        "ideal_days": 3,
        "description": "A serene Eastern Ghats hill station famous for organic coffee plantations, misty viewpoints, Borra Caves limestone formations, and tribal museum culture.",
        "main_attractions": ["Borra Caves", "Araku Tribal Museum", "Padmapuram Botanical Gardens", "Coffee Museum & Plantations", "Katiki Waterfalls", "Galikonda Viewpoint"],
        "hidden_gems": ["Chaparai Water Cascade", "Madagada Sunrise Viewpoint", "Ananthagiri Coffee Estates"],
        "recommended_activities": ["Vistadome or scenic rail journey through tunnels", "Fresh tribal bamboo chicken & Araku coffee tasting", "Limestone cave exploration"],
        "seasons": {"winter": "Crisp 10°C-24°C misty hill weather (AI seasonal estimate).", "summer": "Cooler than coastal plains at 20°C-31°C (AI seasonal estimate).", "monsoon": "Vibrant waterfalls and dense valley fog (AI seasonal estimate)."},
    },
    {
        "destination_name": "Horsley Hills",
        "state_or_region": "Andhra Pradesh, Chittoor District",
        "tags": ["hill station", "hill stations", "hills", "weekend", "budget", "nature", "quiet", "family"],
        "daily_base_pp": 1250,
        "ideal_days": 3,
        "description": "A tranquil, budget-friendly southern Andhra hill retreat surrounded by eucalyptus groves, gentle trekking trails, and sweeping valley viewpoints.",
        "main_attractions": ["Horsley Hills Viewpoint", "Gali Bandalu (Wind Rocks)", "Environmental Park & Mini Zoo", "Mallamma Temple", "Kaigal Waterfalls (en route)", "Gangotri Lake"],
        "hidden_gems": ["Whisper Valley Sunset Point", "Talakona Forest Edge Trail", "Kalyani Giant Eucalyptus Tree"],
        "recommended_activities": ["Sunrise ridge walk", "Zorbing & nature park visit", "Stargazing on clear evenings"],
        "seasons": {"winter": "Cool 14°C-25°C breeze (AI seasonal estimate).", "summer": "Mild 21°C-30°C escape from heat (AI seasonal estimate).", "monsoon": "Green hills with intermittent mist (AI seasonal estimate)."},
    },
    {
        "destination_name": "Lambasingi",
        "state_or_region": "Andhra Pradesh, Alluri Sitharama Raju District",
        "tags": ["hill station", "hill stations", "hills", "mist", "camping", "budget", "nature", "adventure"],
        "daily_base_pp": 1300,
        "ideal_days": 3,
        "description": "Known as the 'Kashmir of Andhra Pradesh', Lambasingi offers misty mornings, strawberry farms, and nearby Kothapalli waterfalls in the Eastern Ghats.",
        "main_attractions": ["Lambasingi Mist Viewpoint", "Kothapalli Waterfalls", "Thajangi Reservoir", "Strawberry & Pepper Farms", "Susan Garden"],
        "hidden_gems": ["Cheruvula Venam Sunrise Ridge", "Narsipatnam Forest Drive"],
        "recommended_activities": ["Early morning cloud-watching", "Campfire & valley photography", "Waterfall trek"],
        "seasons": {"winter": "Chilly 4°C-20°C misty mornings (AI seasonal estimate).", "summer": "Pleasant 18°C-29°C mornings (AI seasonal estimate).", "monsoon": "Heavy greenery and active streams (AI seasonal estimate)."},
    },
    {
        "destination_name": "Coorg",
        "state_or_region": "Karnataka, Western Ghats",
        "tags": ["hill station", "hill stations", "hills", "coffee", "nature", "family", "adventure", "waterfall", "trekking"],
        "daily_base_pp": 1950,
        "ideal_days": 4,
        "description": "Scotland of India — misty coffee estates, Abbey Falls, Raja's Seat sunsets, and rich Kodava cuisine nestled in the Western Ghats.",
        "main_attractions": ["Abbey Falls", "Raja's Seat", "Madikeri Fort", "Dubare Elephant Camp", "Talacauvery", "Namdroling Monastery (Bylakuppe)"],
        "hidden_gems": ["Mandalpatti Jeep Ridge", "Chelavara Falls", "Tadiandamol Base Trail"],
        "recommended_activities": ["Guided coffee & spice plantation walk", "Kodava pandi curry & bamboo shoot lunch", "Sunset at Raja's Seat"],
        "seasons": {"winter": "Cool 13°C-26°C plantation weather (AI seasonal estimate).", "summer": "Warm days 20°C-31°C, cool nights (AI seasonal estimate).", "monsoon": "Lush green hills with heavy rainfall (AI seasonal estimate)."},
    },
    {
        "destination_name": "Ooty",
        "state_or_region": "Tamil Nadu, Nilgiri Hills",
        "tags": ["hill station", "hill stations", "hills", "family", "tea", "lake", "heritage", "toy train"],
        "daily_base_pp": 1900,
        "ideal_days": 4,
        "description": "Classic Nilgiri hill station featuring colonial charm, Botanical Gardens, Ooty Lake boating, Doddabetta Peak, and aromatic tea estates.",
        "main_attractions": ["Government Botanical Garden", "Ooty Lake", "Doddabetta Peak", "Nilgiri Mountain Railway", "Tea Factory & Museum", "Rose Garden"],
        "hidden_gems": ["Avalanche Lake", "Emerald Lake", "Coonoor Dolphin's Nose"],
        "recommended_activities": ["Toy train ride to Coonoor", "Handmade Nilgiri chocolate & tea tasting", "Doddabetta panorama viewing"],
        "seasons": {"winter": "Chilly 9°C-21°C clear skies (AI seasonal estimate).", "summer": "Crisp 15°C-25°C peak family season (AI seasonal estimate).", "monsoon": "Misty hills with regular showers (AI seasonal estimate)."},
    },
    {
        "destination_name": "Chikmagalur",
        "state_or_region": "Karnataka, Western Ghats",
        "tags": ["hill station", "hill stations", "hills", "coffee", "trekking", "adventure", "nature", "budget", "family"],
        "daily_base_pp": 1700,
        "ideal_days": 3,
        "description": "Birthplace of Indian coffee, offering Mullayanagiri's dramatic peaks, serene homestays, Hebbe Falls, and scenic Baba Budangiri ridges.",
        "main_attractions": ["Mullayanagiri Peak", "Baba Budangiri", "Hebbe Falls", "Hirekolale Lake", "Coffee Museum", "Jhari Falls"],
        "hidden_gems": ["Z Point Kemmangundi", "Belavadi Hoysala Temple", "Devaramane Viewpoint"],
        "recommended_activities": ["Sunrise ridge hike at Mullayanagiri", "Estate coffee cupping", "Malnad style Akki Roti breakfast"],
        "seasons": {"winter": "14°C-26°C ideal trekking climate (AI seasonal estimate).", "summer": "19°C-31°C mornings stay cool (AI seasonal estimate).", "monsoon": "Misty peaks and roaring falls (AI seasonal estimate)."},
    },
    {
        "destination_name": "Hampi",
        "state_or_region": "Karnataka, Tungabhadra Basin",
        "tags": ["heritage", "history", "culture", "budget", "architecture", "photography", "temples"],
        "daily_base_pp": 1450,
        "ideal_days": 3,
        "description": "UNESCO World Heritage site of surreal boulder landscapes and Vijayanagara Empire ruins including Virupaksha Temple and the Stone Chariot.",
        "main_attractions": ["Vittala Temple & Stone Chariot", "Virupaksha Temple", "Lotus Mahal", "Matanga Hill Sunrise", "Elephant Stables", "Queen's Bath"],
        "hidden_gems": ["Sanapur Lake Coracle Ride", "Anegundi Heritage Village", "Anjanadri Hill"],
        "recommended_activities": ["Bicycle exploration across ruins", "Sunset climb on Hemakuta Hill", "Coracle ride on Tungabhadra"],
        "seasons": {"winter": "16°C-29°C prime heritage weather (AI seasonal estimate).", "summer": "Hot 26°C-39°C; start early mornings (AI seasonal estimate).", "monsoon": "Green boulder valleys 22°C-30°C (AI seasonal estimate)."},
    },
    {
        "destination_name": "Pondicherry",
        "state_or_region": "Puducherry, Coromandel Coast",
        "tags": ["beach", "coastal", "culture", "food", "cafes", "heritage", "relaxation", "family"],
        "daily_base_pp": 1850,
        "ideal_days": 4,
        "description": "A charming coastal town combining French Quarter mustard-yellow boulevards, Promenade seafront walks, Auroville serenity, and fusion cafes.",
        "main_attractions": ["Rock Beach Promenade", "White Town French Quarter", "Aurobindo Ashram", "Auroville Matrimandir Viewpoint", "Paradise Beach", "Basilica of the Sacred Heart"],
        "hidden_gems": ["Pichavaram Mangrove Boating (day trip)", "Serenity Beach Sunrise", "Chunnambar Backwaters"],
        "recommended_activities": ["White Town bicycle heritage tour", "French-Tamil café hopping", "Sunrise walk on Promenade"],
        "seasons": {"winter": "Pleasant 21°C-30°C coastal breeze (AI seasonal estimate).", "summer": "Warm 27°C-36°C; great evening sea breeze (AI seasonal estimate).", "monsoon": "Oct-Dec northeast rain spells (AI seasonal estimate)."},
    },
    {
        "destination_name": "Gokarna",
        "state_or_region": "Karnataka, Uttara Kannada",
        "tags": ["beach", "adventure", "trekking", "budget", "coastal", "chill", "nature"],
        "daily_base_pp": 1500,
        "ideal_days": 4,
        "description": "Laid-back coastal temple town famed for its iconic five-beach cliffside trek (Kudle to Paradise Beach) and peaceful Arabian Sea coves.",
        "main_attractions": ["Om Beach", "Kudle Beach", "Half Moon & Paradise Beach", "Mahabaleshwar Temple", "Mirjan Fort", "Vibhooti Falls"],
        "hidden_gems": ["Yana Rocks Limestone Monoliths", "Nirvana Beach", "Belekan Cove"],
        "recommended_activities": ["5-beach coastal cliff trek", "Sunset kayaking at Om Beach", "Mirjan Fort history walk"],
        "seasons": {"winter": "20°C-31°C sunny beach weather (AI seasonal estimate).", "summer": "25°C-35°C warm coastal climate (AI seasonal estimate).", "monsoon": "Dramatic waves & green cliffs (AI seasonal estimate)."},
    },
    {
        "destination_name": "Mysore",
        "state_or_region": "Karnataka",
        "tags": ["heritage", "family", "culture", "food", "palace", "budget", "sightseeing"],
        "daily_base_pp": 1600,
        "ideal_days": 3,
        "description": "Cultural capital of Karnataka known for the illuminated Mysore Palace, Chamundi Hills, Devaraja Market, and iconic Mysore Pak sweets.",
        "main_attractions": ["Mysore Palace", "Chamundi Hill Temple", "Brindavan Gardens", "St. Philomena's Cathedral", "Mysore Zoo", "Devaraja Market"],
        "hidden_gems": ["Karanji Lake Butterfly Park", "Somnathpur Chennakesava Temple", "Rail Museum"],
        "recommended_activities": ["Sunday evening palace illumination", "Traditional Mysore Masala Dosa & Mysore Pak trail", "Heritage walk"],
        "seasons": {"winter": "17°C-28°C crisp & pleasant (AI seasonal estimate).", "summer": "22°C-34°C mornings ideal (AI seasonal estimate).", "monsoon": "20°C-28°C lush gardens (AI seasonal estimate)."},
    },
    {
        "destination_name": "Wayanad",
        "state_or_region": "Kerala, Western Ghats",
        "tags": ["hill station", "hill stations", "hills", "nature", "adventure", "wildlife", "family", "waterfall"],
        "daily_base_pp": 1950,
        "ideal_days": 4,
        "description": "Lush green highlands of northern Kerala featuring prehistoric Edakkal Caves, Banasura Sagar Dam, misty Chembra Peak, and spice trails.",
        "main_attractions": ["Edakkal Caves", "Banasura Sagar Dam", "Soochipara Waterfalls", "Pookode Lake", "Chembra Peak Viewpoint", "Kuruva Island"],
        "hidden_gems": ["Lakkidi Ghat Viewpoint", "Neelimala Viewpoint", "Kanthanpara Falls"],
        "recommended_activities": ["Bamboo rafting & cave hike", "Malabar spice & tea shopping", "Wildlife sanctuary morning safari"],
        "seasons": {"winter": "15°C-27°C misty mornings (AI seasonal estimate).", "summer": "20°C-32°C pleasant forest canopy (AI seasonal estimate).", "monsoon": "Lush green monsoon paradise (AI seasonal estimate)."},
    },
    {
        "destination_name": "Munnar",
        "state_or_region": "Kerala, Idukki",
        "tags": ["hill station", "hill stations", "hills", "tea", "nature", "family", "honeymoon", "mountains"],
        "daily_base_pp": 2100,
        "ideal_days": 4,
        "description": "Rolling emerald tea plantations, Eravikulam National Park, Mattupetty Dam, and cool mountain passes in Kerala's High Ranges.",
        "main_attractions": ["Eravikulam National Park", "Tea Museum", "Mattupetty Dam", "Top Station", "Echo Point", "Attukad Waterfalls"],
        "hidden_gems": ["Kolukkumalai Sunrise Jeep Point", "Lockhart Gap", "Chinnar Wildlife Corridor"],
        "recommended_activities": ["Tea estate sunrise trek", "Kerala sadya & cardamom tea tasting", "Spice garden tour"],
        "seasons": {"winter": "11°C-22°C crisp mountain air (AI seasonal estimate).", "summer": "17°C-27°C refreshing escape (AI seasonal estimate).", "monsoon": "Misty hills & roaring cascades (AI seasonal estimate)."},
    },
    {
        "destination_name": "Udaipur",
        "state_or_region": "Rajasthan",
        "tags": ["heritage", "luxury", "family", "culture", "lakes", "palace", "photography", "food"],
        "daily_base_pp": 2400,
        "ideal_days": 4,
        "description": "City of Lakes renowned for City Palace, Lake Pichola boat rides, Aravalli views from Monsoon Palace, and Rajasthani haveli hospitality.",
        "main_attractions": ["City Palace", "Lake Pichola & Jag Mandir", "Saheliyon-ki-Bari", "Bagore Ki Haveli", "Sajjangarh Monsoon Palace", "Fateh Sagar Lake"],
        "hidden_gems": ["Bahubali Hills Badi Lake", "Ambrai Ghat Sunset", "Shilpgram Crafts Village"],
        "recommended_activities": ["Sunset boat ride on Lake Pichola", "Dharohar folk dance show", "Dal Baati Churma dinner"],
        "seasons": {"winter": "11°C-26°C peak royal season (AI seasonal estimate).", "summer": "Hot 26°C-40°C (AI seasonal estimate).", "monsoon": "Scenic brimming lakes 24°C-32°C (AI seasonal estimate)."},
    },
]


@dataclass
class AgentRunResult:
    """Wrapper returning agent output plus execution metadata for logs."""

    output: DestinationAgentOutput
    attempts: int
    duration_ms: int
    error: str = ""


class DestinationAgent:
    """Agent 1: Analyzes preferences and recommends ranked travel destinations."""

    def __init__(
        self,
        llm_service: Optional[OllamaLLMService] = None,
        maps_service: Optional[MapsService] = None,
        weather_service: Optional[WeatherService] = None,
    ) -> None:
        self.llm = llm_service or OllamaLLMService()
        self.maps = maps_service
        self.weather = weather_service

    def run(
        self,
        req: UserTravelRequest,
        rejected_destinations: Optional[List[str]] = None,
        feedback_reason: str = "",
    ) -> AgentRunResult:
        """Execute Destination Agent via Ollama LLM with structured fallback."""
        rejected = [d.strip() for d in (rejected_destinations or []) if d.strip()]
        maps = self.maps or MapsService(enabled=req.use_live_apis)
        weather = self.weather or WeatherService(enabled=req.use_live_apis)

        # Optional live context before LLM call when user enables external APIs
        live_context: Dict[str, Any] = {}
        if req.use_live_apis and req.destination_preference.lower() not in {
            "any",
            "any suitable destination",
            "surprise me",
            "hill stations",
            "beaches",
        }:
            target_place = req.selected_destination_override or req.destination_preference
            route_info = maps.estimate_route_distance_km(req.starting_location, target_place)
            if route_info:
                coords = route_info["destination_coords"]
                pois = maps.fetch_nearby_pois(coords["lat"], coords["lon"])
                wx = weather.get_forecast_if_available(
                    coords["lat"], coords["lon"], req.start_date, req.duration_days
                )
                live_context = {
                    "verified_route_info": route_info,
                    "verified_nearby_pois": pois,
                    "verified_weather": wx,
                }

        payload = {
            "starting_location": req.starting_location,
            "destination_preference": req.destination_preference,
            "selected_destination_override": req.selected_destination_override,
            "budget_inr": req.budget_inr,
            "num_travelers": req.num_travelers,
            "duration_days": req.duration_days,
            "start_date": req.start_date,
            "travel_style": req.travel_style,
            "preferred_transportation": req.preferred_transportation,
            "accommodation_preference": req.accommodation_preference,
            "interests": req.interests,
            "rejected_destinations": rejected,
            "coordinator_feedback": feedback_reason,
            "optional_live_context": live_context,
        }

        llm_res = self.llm.generate_structured(
            system_prompt=DESTINATION_AGENT_SYSTEM_PROMPT,
            user_payload=payload,
            response_model=DestinationAgentOutput,
            model=req.llm_model,
        )

        if llm_res.success and isinstance(llm_res.data, DestinationAgentOutput):
            output = llm_res.data
            output.used_fallback = False
            output.model_used = llm_res.model_used
            output = self._post_process_output(output, req, rejected, live_context, maps, weather)
            return AgentRunResult(
                output=output,
                attempts=llm_res.attempts,
                duration_ms=llm_res.duration_ms,
                error="",
            )

        # Graceful fallback when Ollama is offline or invalid after retries
        fallback_output = self._fallback_destinations(
            req=req,
            rejected=rejected,
            feedback_reason=feedback_reason,
            maps=maps,
            weather=weather,
            live_context=live_context,
        )
        return AgentRunResult(
            output=fallback_output,
            attempts=max(1, llm_res.attempts),
            duration_ms=llm_res.duration_ms,
            error=llm_res.error,
        )

    def _post_process_output(
        self,
        output: DestinationAgentOutput,
        req: UserTravelRequest,
        rejected: List[str],
        live_context: Dict[str, Any],
        maps: MapsService,
        weather: WeatherService,
    ) -> DestinationAgentOutput:
        """Enforce rejection filter, user override, and honest live-API annotations."""
        rejected_lower = {r.lower() for r in rejected}
        filtered = [
            r for r in output.recommendations if r.destination_name.lower() not in rejected_lower
        ]
        if not filtered:
            return self._fallback_destinations(req, rejected, "All LLM picks were rejected", maps, weather, live_context)

        output.recommendations = filtered[:3]
        if req.selected_destination_override:
            override_lower = req.selected_destination_override.lower()
            for rec in output.recommendations:
                if rec.destination_name.lower() == override_lower:
                    output.selected_primary_destination = rec.destination_name
                    break
            else:
                output.selected_primary_destination = output.recommendations[0].destination_name
        else:
            names = {r.destination_name.lower(): r.destination_name for r in output.recommendations}
            if output.selected_primary_destination.lower() not in names:
                output.selected_primary_destination = output.recommendations[0].destination_name

        # Attach live verified data if present
        if live_context and output.recommendations:
            primary = output.recommendations[0]
            route = live_context.get("verified_route_info")
            if route:
                primary.estimated_travel_distance_km = route["estimated_road_km"]
                primary.estimated_travel_distance_text = (
                    f"~{route['estimated_road_km']} km road est. (OSM verified coordinates)"
                )
                primary.verified_coordinates = route["destination_coords"]
                primary.data_source = "AI Estimate + OpenStreetMap"
            pois = live_context.get("verified_nearby_pois") or []
            if pois:
                for p in pois[:2]:
                    if p not in primary.main_attractions:
                        primary.main_attractions.append(p)
            wx = live_context.get("verified_weather")
            if wx and wx.get("verified"):
                primary.verified_weather_summary = wx["summary"]
                primary.seasonal_weather_note = wx["summary"]
                primary.data_source = "AI Estimate + OpenStreetMap + Open-Meteo"

        return output

    @staticmethod
    def _season_from_date(start_date: str) -> str:
        try:
            month = datetime.strptime(start_date, "%Y-%m-%d").month
        except ValueError:
            return "winter"
        if month in (11, 12, 1, 2):
            return "winter"
        if month in (3, 4, 5):
            return "summer"
        return "monsoon"

    @staticmethod
    def _estimate_distance(origin: str, dest_name: str, maps: MapsService) -> float:
        if maps.enabled:
            route = maps.estimate_route_distance_km(origin, dest_name)
            if route:
                return float(route["estimated_road_km"])

        o_key = origin.strip().lower()
        d_key = dest_name.strip().lower()
        o_coords = next((v for k, v in CITY_COORDS.items() if k in o_key or o_key in k), None)
        d_coords = next((v for k, v in CITY_COORDS.items() if k in d_key or d_key in k), None)
        if o_coords and d_coords:
            crow = haversine_km(o_coords[0], o_coords[1], d_coords[0], d_coords[1])
            return max(65.0, round(crow * 1.24, 1))
        return 420.0

    def _fallback_destinations(
        self,
        req: UserTravelRequest,
        rejected: List[str],
        feedback_reason: str,
        maps: MapsService,
        weather: WeatherService,
        live_context: Dict[str, Any],
    ) -> DestinationAgentOutput:
        """Dynamic rule-and-geography fallback when local Ollama LLM is unavailable."""
        pref = (req.selected_destination_override or req.destination_preference).strip().lower()
        rejected_lower = {r.lower() for r in rejected}
        season = self._season_from_date(req.start_date)
        interest_tokens = {tok.lower() for i in req.interests for tok in i.split()}

        scored: List[Tuple[float, Dict[str, Any], float, float]] = []

        for profile in DESTINATION_PROFILES:
            name = profile["destination_name"]
            if name.lower() in rejected_lower:
                continue

            dist_km = self._estimate_distance(req.starting_location, name, maps)
            # Estimate total group cost baseline
            transport_est = max(700.0, dist_km * 2.0 * 1.65) * req.num_travelers
            stay_est = max(1, req.duration_days - 1) * max(1, (req.num_travelers + 1) // 2) * 1500.0
            daily_living = profile["daily_base_pp"] * 0.68 * req.num_travelers * req.duration_days
            est_min_budget = round(transport_est + stay_est + daily_living, -2)

            score = 68.0
            # Direct preference match
            if pref == name.lower() or pref in name.lower() or name.lower() in pref:
                score += 30.0
            # Category / tag match (e.g. "hill stations", "beach", "heritage")
            tag_hits = sum(
                1 for t in profile["tags"]
                if t in pref or any(word in t for word in pref.split())
            )
            score += min(22.0, tag_hits * 11.0)

            # Interest overlap
            interest_hits = sum(
                1 for t in profile["tags"] if any(tok in t or t in tok for tok in interest_tokens)
            )
            score += min(10.0, interest_hits * 3.0)

            # Budget fit
            if est_min_budget <= req.budget_inr:
                score += 10.0
            elif est_min_budget <= req.budget_inr * 1.15:
                score += 2.0
            else:
                penalty = min(30.0, ((est_min_budget - req.budget_inr) / max(1.0, req.budget_inr)) * 45.0)
                score -= penalty

            # Duration & distance practicality
            if req.duration_days <= 3 and dist_km > 900:
                score -= 14.0
            elif dist_km <= 650:
                score += 5.0

            if "any" in pref or "flexible" in pref or "surprise" in pref:
                # Favor great balance of cost & proximity for open-ended queries
                if est_min_budget <= req.budget_inr and dist_km <= 750:
                    score += 8.0

            bounded_score = int(max(35, min(98, round(score))))
            scored.append((bounded_score, profile, dist_km, est_min_budget))

        # Handle custom city preference not in catalog (e.g., "Munnar", "Jaipur", "Ooty", or any custom place)
        exact_in_catalog = any(
            p["destination_name"].lower() == pref or pref in p["destination_name"].lower()
            for _, p, _, _ in scored
        )
        is_generic_pref = any(
            k in pref for k in ("any", "hill", "beach", "mountain", "heritage", "nature", "adventure", "flexible", "surprise")
        )

        scored.sort(key=lambda item: item[0], reverse=True)

        recommendations: List[DestinationRecommendation] = []
        if not exact_in_catalog and not is_generic_pref and pref not in rejected_lower:
            custom_name = (req.selected_destination_override or req.destination_preference).strip().title()
            dist_km = self._estimate_distance(req.starting_location, custom_name, maps)
            est_min = round(
                max(750.0, dist_km * 3.2) * req.num_travelers
                + max(1, req.duration_days - 1) * max(1, (req.num_travelers + 1) // 2) * 1400.0
                + 1100.0 * req.num_travelers * req.duration_days,
                -2,
            )
            travel_hrs = max(2, int(round(dist_km / 52.0)))
            recommendations.append(
                DestinationRecommendation(
                    destination_name=custom_name,
                    state_or_region="User Requested Destination",
                    description=f"Tailored travel plan for {custom_name}, balancing sightseeing, local culture, and {req.travel_style.lower()}-tier comfort from {req.starting_location}.",
                    main_attractions=[
                        f"{custom_name} Old Town & Heritage Core",
                        f"{custom_name} Central Viewpoint / Waterfront",
                        f"{custom_name} Local Cultural Museum",
                        f"{custom_name} Famous Bazaar & Craft Street",
                    ],
                    hidden_gems=[
                        f"Quiet Morning Walk near {custom_name} Outskirts",
                        f"Local Artisan & Street Food Lane in {custom_name}",
                    ],
                    recommended_activities=[
                        f"Guided heritage & culture walk in {custom_name}",
                        f"Regional culinary trail tailored to {', '.join(req.interests[:2])}",
                        "Sunset viewpoint & relaxed evening market visit",
                    ],
                    estimated_travel_distance_km=dist_km,
                    estimated_travel_distance_text=f"~{int(dist_km)} km (~{travel_hrs} hrs by road/rail)",
                    estimated_days=req.duration_days,
                    estimated_min_budget_inr=est_min,
                    suitability_score=88 if est_min <= req.budget_inr * 1.1 else 68,
                    seasonal_weather_note="Seasonal AI estimate; check local forecast 7 days before departure.",
                    reasons_for_recommendation=[
                        f"Directly matches your requested destination: {custom_name}.",
                        f"Structured for a {req.duration_days}-day {req.travel_style.lower()} trip for {req.num_travelers} traveler(s).",
                        f"Aligned with interests: {', '.join(req.interests[:3])}.",
                    ],
                    data_source="Rule-Based Fallback Estimate (Ollama Offline)",
                )
            )

        for score, profile, dist_km, est_min in scored:
            if len(recommendations) >= 3:
                break
            travel_hrs = max(2, int(round(dist_km / 52.0)))
            rec = DestinationRecommendation(
                destination_name=profile["destination_name"],
                state_or_region=profile["state_or_region"],
                description=profile["description"],
                main_attractions=list(profile["main_attractions"]),
                hidden_gems=list(profile["hidden_gems"]),
                recommended_activities=list(profile["recommended_activities"]),
                estimated_travel_distance_km=dist_km,
                estimated_travel_distance_text=f"~{int(dist_km)} km (~{travel_hrs} hrs by {req.preferred_transportation.lower()} / road)",
                estimated_days=min(req.duration_days, profile["ideal_days"]) if req.duration_days >= profile["ideal_days"] else req.duration_days,
                estimated_min_budget_inr=est_min,
                suitability_score=score,
                seasonal_weather_note=profile["seasons"].get(season, "Pleasant seasonal conditions (AI estimate)."),
                reasons_for_recommendation=[
                    f"Matches '{req.destination_preference}' preference & {req.travel_style} travel style.",
                    f"Accessible from {req.starting_location} (~{int(dist_km)} km) within a {req.duration_days}-day window.",
                    f"Estimated baseline group cost (~₹{int(est_min):,}) evaluated against your ₹{int(req.budget_inr):,} budget.",
                ],
                data_source="Rule-Based Fallback Estimate (Ollama Offline)",
            )
            recommendations.append(rec)

        primary = recommendations[0]
        if live_context:
            route = live_context.get("verified_route_info")
            if route:
                primary.estimated_travel_distance_km = route["estimated_road_km"]
                primary.verified_coordinates = route["destination_coords"]
                primary.data_source = "Fallback Estimate + OpenStreetMap"
            wx = live_context.get("verified_weather")
            if wx and wx.get("verified"):
                primary.verified_weather_summary = wx["summary"]
                primary.seasonal_weather_note = wx["summary"]

        summary_note = (
            f"Evaluated destinations from {req.starting_location} for {req.num_travelers} traveler(s) "
            f"over {req.duration_days} days with a ₹{int(req.budget_inr):,} budget. "
            f"Top pick: {primary.destination_name} (Suitability {primary.suitability_score}/100)."
        )
        if feedback_reason:
            summary_note += f" Adjusted for coordinator feedback: {feedback_reason}."

        return DestinationAgentOutput(
            agent_name="Destination Agent",
            selected_primary_destination=primary.destination_name,
            recommendations=recommendations,
            analysis_summary=summary_note,
            used_fallback=True,
            model_used=f"{req.llm_model} (fallback)",
        )
