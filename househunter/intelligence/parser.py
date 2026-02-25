"""Claude API integration for parsing Japanese akiya listing text.

Uses claude-sonnet-4-6 to extract structured data from Japanese property
descriptions and classify condition, detect municipality programs, etc.
"""

import json
import logging
from typing import Optional

import anthropic
from tenacity import retry, stop_after_attempt, wait_exponential

from househunter.config import settings


logger = logging.getLogger(__name__)

# Condition levels for consistent classification
CONDITION_MAP = {
    "move_in": 1,
    "light_fixer": 2,
    "major_reno": 3,
    "ruin": 4,
}

PARSE_PROMPT = """You are a real estate analyst specializing in Japanese akiya (vacant/abandoned property) listings.

Analyze the following Japanese property listing text and extract structured information.
Return ONLY valid JSON matching the schema below — no markdown, no explanation.

SCHEMA:
{
  "condition_label": "move_in" | "light_fixer" | "major_reno" | "ruin",
  "condition_notes": "brief English explanation of condition assessment",
  "structure_type": "kominka" | "modern" | "apartment" | "land_only" | "other",
  "year_built_approx": null or integer year,
  "has_mains_water": true | false | null,
  "has_city_sewage": true | false | null,
  "has_gas": true | false | null,
  "has_lp_gas": true | false | null,
  "has_ac": true | false | null,
  "broadband_available": true | false | null,
  "municipality_program": true | false,
  "municipality_program_details": "brief English summary of any subsidies/incentives or null",
  "climate_zone": "heavy_snow" | "mild_snow" | "snow_free" | "pacific" | "sea_of_japan" | "mountain" | null,
  "summary_en": "2-3 sentence English summary of the property for a Western buyer"
}

CONDITION LABELS:
- move_in: habitable as-is, perhaps cosmetic updates needed
- light_fixer: needs work but structurally sound (kitchen, bathroom, flooring)
- major_reno: significant structural or system work needed
- ruin: partially/fully collapsed or uninhabitable without full rebuild

LISTING TEXT:
{listing_text}
"""


class ListingParser:
    """Parse Japanese property listing text using Claude."""

    def __init__(self):
        self.client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=30),
    )
    def parse(self, listing_text: str, title: str = "") -> Optional[dict]:
        """
        Send listing text to Claude and get structured property data.
        Returns parsed dict or None on failure.
        """
        if not listing_text and not title:
            return None

        text_to_parse = f"TITLE: {title}\n\n{listing_text}" if title else listing_text

        # Truncate to ~6k chars to stay within context while keeping costs low
        text_to_parse = text_to_parse[:6000]

        try:
            message = self.client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=1024,
                messages=[
                    {
                        "role": "user",
                        "content": PARSE_PROMPT.format(listing_text=text_to_parse),
                    }
                ],
            )

            response_text = message.content[0].text.strip()

            # Strip any accidental markdown code fences
            if response_text.startswith("```"):
                response_text = response_text.split("```")[1]
                if response_text.startswith("json"):
                    response_text = response_text[4:]

            parsed = json.loads(response_text)
            return parsed

        except json.JSONDecodeError as e:
            logger.error(f"[parser] JSON parse error: {e}")
            return None
        except anthropic.APIError as e:
            logger.error(f"[parser] Claude API error: {e}")
            raise  # Let tenacity retry

    def condition_score(self, label: str) -> int:
        return CONDITION_MAP.get(label, 0)
