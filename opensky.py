import requests
import time
from datetime import datetime
import pync

# OpenSky Network API Client Credentials
# Get these from https://opensky-network.org/my-opensky/account
CLIENT_ID = "xxx-api-client"      # Put your client_id here
CLIENT_SECRET = "JSONSecretKey"  # Put your client_secret here

# LaGuardia Airport coordinates
LGA_LAT = 40.7769
LGA_LON = -73.8740

# Expanded area around LaGuardia to catch all approaches
APPROACH_BOX = {
    'min_lat': 40.70,
    'max_lat': 40.85,
    'min_lon': -73.95,
    'max_lon': -73.80
}

# Global variable to store the access token and expiry
access_token = None
token_expiry = 0

def get_access_token():
    """Get an OAuth2 access token from OpenSky"""
    global access_token, token_expiry
    
    # Check if we have a valid token
    if access_token and time.time() < token_expiry:
        return access_token
    
    # Request a new token
    if not CLIENT_ID or not CLIENT_SECRET:
        print("Warning: No API credentials provided. Using anonymous access (very limited).")
        return None
    
    try:
        token_url = "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
        
        data = {
            'grant_type': 'client_credentials',
            'client_id': CLIENT_ID,
            'client_secret': CLIENT_SECRET
        }
        
        response = requests.post(token_url, data=data, timeout=10)
        
        if response.status_code == 200:
            token_data = response.json()
            access_token = token_data['access_token']
            # Token expires in 30 minutes, refresh a bit early
            token_expiry = time.time() + 1500  # 25 minutes
            print("✓ Access token obtained successfully")
            return access_token
        else:
            print(f"Error getting access token: Status {response.status_code}")
            print(response.text)
            return None
    except Exception as e:
        print(f"Error getting access token: {e}")
        return None

def get_flights_in_area():
    """Fetch flights in the LaGuardia approach area with OAuth2 authentication"""
    url = "https://opensky-network.org/api/states/all"
    params = {
        'lamin': APPROACH_BOX['min_lat'],
        'lamax': APPROACH_BOX['max_lat'],
        'lomin': APPROACH_BOX['min_lon'],
        'lomax': APPROACH_BOX['max_lon']
    }
    
    try:
        # Get access token
        token = get_access_token()
        
        # Make request with or without authentication
        if token:
            headers = {'Authorization': f'Bearer {token}'}
            response = requests.get(url, params=params, headers=headers, timeout=10)
        else:
            response = requests.get(url, params=params, timeout=10)
        
        if response.status_code == 200:
            return response.json()
        elif response.status_code == 401:
            print("Authentication failed! Token may have expired. Will retry...")
            # Force token refresh on next call
            global access_token
            access_token = None
            return None
        elif response.status_code == 429:
            print(f"Rate limit exceeded!")
            # Check for retry-after header
            retry_after = response.headers.get('X-Rate-Limit-Retry-After-Seconds')
            if retry_after:
                print(f"Try again in {retry_after} seconds")
            return None
        else:
            print(f"Error: Status code {response.status_code}")
            return None
    except Exception as e:
        print(f"Error fetching data: {e}")
        return None

def determine_runway(heading):
    """
    Determine which runway based on heading
    LaGuardia runways:
    - Runway 4/22: heading ~40° or ~220°
    - Runway 13/31: heading ~130° or ~310°
    """
    if heading is None:
        return "Unknown"
    
    # Normalize heading to 0-360
    heading = heading % 360
    
    # Runway 4 (heading ~40°)
    if 10 <= heading <= 70:
        return "Runway 4"
    # Runway 13 (heading ~130°)
    elif 100 <= heading <= 160:
        return "Runway 13"
    # Runway 22 (heading ~220°)
    elif 190 <= heading <= 250:
        return "Runway 22"
    # Runway 31 (heading ~310°)
    elif 280 <= heading <= 340:
        return "Runway 31"
    else:
        return "Unknown Runway"

def is_landing_at_lga(flight_data):
    """
    Determine if a flight is likely landing at LaGuardia
    Checks for low altitude and descending
    """
    altitude = flight_data[7]  # altitude in meters
    vertical_rate = flight_data[11]  # m/s
    
    # Check if descending and at landing altitude
    if (altitude and altitude < 1000 and  # Below ~3,280 feet
        vertical_rate and vertical_rate < -1):  # Descending
        return True
    return False

def send_notification(callsign, altitude_ft, heading, runway):
    """Send a desktop notification for a landing"""
    try:
        pync.notify(
            f'Flight: {callsign}\nAltitude: {altitude_ft}ft\nRunway: {runway}\nHeading: {heading}°',
            title='✈️ Landing at LaGuardia',
            group='com.lga.allandings'
        )
    except Exception as e:
        print(f"Notification error: {e}")

def test_notification():
    """Test the notification system with fake flight data"""
    print("\n" + "="*50)
    print("TESTING NOTIFICATION SYSTEM")
    print("="*50)
    print("Sending test notification...")
    print("Check the top-right corner of your screen!\n")
    
    send_notification("TEST123", 2500, 45, "Runway 4")
    
    print("✓ Test notification sent!")
    print("Did you see it in the top-right corner?")
    print("="*50 + "\n")
    
    time.sleep(3)

def track_landings():
    """Main tracking loop with notifications"""
    print("Starting LaGuardia Airport landing tracker (ALL RUNWAYS)...")
    
    # Check if credentials are set
    if CLIENT_ID and CLIENT_SECRET:
        print(f"Using OAuth2 authentication")
        print("Getting access token...")
        token = get_access_token()
        if token:
            print("✓ Authenticated successfully")
            print("Rate limit: 4000 requests per day (or 8000 if feeding data)")
        else:
            print("✗ Authentication failed - check your credentials")
            print("Continuing with anonymous access...")
    else:
        print("WARNING: Running without authentication - very limited requests!")
        print("Create API client at https://opensky-network.org/my-opensky/account")
    
    print("Desktop notifications enabled!")
    print("Press Ctrl+C to stop\n")
    
    tracked_flights = set()
    
    while True:
        data = get_flights_in_area()
        
        if data and data['states']:
            for flight in data['states']:
                callsign = flight[1].strip() if flight[1] else "Unknown"
                
                if is_landing_at_lga(flight) and callsign not in tracked_flights:
                    tracked_flights.add(callsign)
                    altitude_m = flight[7]
                    altitude_ft = int(altitude_m * 3.28084) if altitude_m else "N/A"
                    heading = flight[10] if flight[10] else "N/A"
                    runway = determine_runway(flight[10])
                    
                    # Print to console
                    timestamp = datetime.now().strftime('%H:%M:%S')
                    print(f"[{timestamp}] Flight {callsign} landing at LGA - "
                          f"{runway} - Altitude: {altitude_ft}ft, Heading: {heading}°")
                    
                    # Send desktop notification
                    send_notification(callsign, altitude_ft, heading, runway)
                    
                    # Optional: Log to file
                    with open('lga_all_landings.log', 'a') as f:
                        f.write(f"{datetime.now()},{callsign},{runway},{altitude_ft},{heading}\n")
        
        # Wait between requests (30 seconds with auth, 60 without)
        wait_time = 30 if (CLIENT_ID and CLIENT_SECRET) else 60
        time.sleep(wait_time)

if __name__ == "__main__":
    # Run notification test first
    test_notification()
    
    try:
        track_landings()
    except KeyboardInterrupt:
        print("\nTracking stopped.")
