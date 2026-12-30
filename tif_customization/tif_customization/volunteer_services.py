# Copyright (c) 2026, TIF Customization and contributors
# License: MIT
"""Standard "Service Offered" categories for volunteers."""

from __future__ import annotations

import re

PROOFREADER = "Proofreader"
TYPIST = "Typist"
EVENT_ORGANIZATION = "Event Organization"
DIGITAL_MARKETING = "Digital Marketing (Social Media)"
FIELD_MARKETING = "Field Marketing & Training"
WEB = "Web Designer / Developer"
AUDIO_VIDEO = "Audio / Video Editing"
GRAPHIC_DESIGNER = "Graphic Designer"
TRANSPORTATION = "Transportation with Vehicle"
SPACE_PROVIDER = "Space Provider (Training / Official Use)"

SERVICES = (
	PROOFREADER,
	TYPIST,
	EVENT_ORGANIZATION,
	DIGITAL_MARKETING,
	FIELD_MARKETING,
	WEB,
	AUDIO_VIDEO,
	GRAPHIC_DESIGNER,
	TRANSPORTATION,
	SPACE_PROVIDER,
)

OUTSIDE_PAKISTAN = "Outside Pakistan"

# Google Form answer "Space provider for( Training Session, Official Use)" contains a comma.
_SPACE_PROVIDER_RE = re.compile(r"space\s+provider\s*(?:for)?\s*\([^)]*\)", re.I)
_TYPIST_RE = re.compile(r"^typist\s*\(([^)]*)\)$", re.I)
_EMPTY_ANSWERS = {"no", "none", "nothing", "nil", "n/a", "na", "-", "no i have mentioned all my points"}


def _key(text):
	return re.sub(r"\s+", " ", (text or "").strip().lower())


_ALIASES = {_key(s): s for s in SERVICES}
_ALIASES.update(
	{
		"proofreading": PROOFREADER,
		"proof reader": PROOFREADER,
		"digital marketing": DIGITAL_MARKETING,
		"digital marketing (social media marketing)": DIGITAL_MARKETING,
		"social media marketing": DIGITAL_MARKETING,
		"web designer": WEB,
		"web developer": WEB,
		"web designer/developer": WEB,
		"audio editing": AUDIO_VIDEO,
		"video editing": AUDIO_VIDEO,
		"audio/video editing": AUDIO_VIDEO,
		"space provider": SPACE_PROVIDER,
	}
)


def split_services(raw):
	"""Split a comma / semicolon / newline separated list, ignoring commas inside brackets."""
	text = _SPACE_PROVIDER_RE.sub(SPACE_PROVIDER, str(raw or ""))
	parts, buf, depth = [], [], 0
	for ch in text:
		if ch == "(":
			depth += 1
		elif ch == ")":
			depth = max(depth - 1, 0)
		if ch in ";\n" or (ch == "," and not depth):
			parts.append("".join(buf))
			buf, depth = [], 0
			continue
		buf.append(ch)
	parts.append("".join(buf))
	return [p.strip() for p in parts if p.strip()]


def canonical_service(label):
	"""Return the standard category for a known answer, else None."""
	key = _key(label)
	if key in _ALIASES:
		return _ALIASES[key]
	if _TYPIST_RE.match(key):
		return TYPIST
	if key.startswith("space provider"):
		return SPACE_PROVIDER
	return None


def _ordered(labels):
	seen, out = set(), []
	for label in labels:
		key = _key(label)
		if key and key not in seen:
			seen.add(key)
			out.append(label)
	rank = {s: i for i, s in enumerate(SERVICES)}
	return sorted(out, key=lambda s: rank.get(s, len(SERVICES)))


def normalize_services(raw):
	"""Map known answers to standard categories; keep free text as written."""
	return _ordered(canonical_service(p) or p for p in split_services(raw))


def is_empty_answer(text):
	return _key(text).strip(" .") in _EMPTY_ANSWERS or not _key(text)


def services_from_form(proofreader="", columns=(), other_skills=""):
	"""Convert Google Form skill columns into (services, details).

	`columns` holds the remaining skill answers (IT, Marketing, Data Entry, Administration).
	`details` keeps what the standard categories drop: languages, sub-skills and other skills.
	"""
	services, details = [], {}

	def note(label, value):
		bucket = details.setdefault(label, [])
		if value and _key(value) not in {_key(v) for v in bucket}:
			bucket.append(value)

	for lang in split_services(proofreader):
		services.append(PROOFREADER)
		if _key(lang) != _key(PROOFREADER):
			note(PROOFREADER, lang)

	for column in columns:
		for part in split_services(column):
			service = canonical_service(part)
			if not service:
				if not is_empty_answer(part):
					note("Other skills", part)
				continue
			services.append(service)
			typist = _TYPIST_RE.match(part)
			if typist:
				note(TYPIST, typist.group(1).strip())
			elif service in (WEB, AUDIO_VIDEO) and _key(part) != _key(service):
				note(service, part)

	if not is_empty_answer(other_skills):
		note("Other skills", re.sub(r"\s+", " ", str(other_skills).strip()))

	lines = [
		f"{label}: {', '.join(details[label])}"
		for label in (PROOFREADER, TYPIST, WEB, AUDIO_VIDEO)
		if details.get(label)
	]
	if details.get("Other skills"):
		lines.append("Other skills: " + " | ".join(details["Other skills"]))
	return _ordered(services), "\n".join(lines)
