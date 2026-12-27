"""Ask the browser for a location, rounded before it leaves the browser."""

DECIMALS = 2  # about 1 km

HTML = '<button>Share my location</button> <span></span>'

# Our own few lines, so no third-party component ever sees the location.
JS = """
export default ({ parentElement, setTriggerValue }) => {
  const button = parentElement.querySelector("button")
  const note = parentElement.querySelector("span")
  const round = (x) => Math.round(x * 100) / 100
  button.onclick = () => {
    note.textContent = "Waiting for your browser..."
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        note.textContent = ""
        setTriggerValue("location",
          { lat: round(coords.latitude), lon: round(coords.longitude) })
      },
      (error) => { note.textContent = "Location unavailable: " + error.message },
      { enableHighAccuracy: false, timeout: 20000 })
  }
}
"""


def rounded(lat, lon):
    return round(lat, DECIMALS), round(lon, DECIMALS)


def share_location():
    """Show the button. Returns (lat, lon) on the run after the user allows it."""
    import streamlit as st  # only the dashboard needs it

    button = st.components.v2.component("share_location", html=HTML, js=JS)
    found = button(key="share_location", on_location_change=lambda: None).location
    return rounded(found["lat"], found["lon"]) if found else None
