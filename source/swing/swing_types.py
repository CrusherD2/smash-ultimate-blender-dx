"""Swing chain types and their physics, taken from the vanilla fighters' swing.prc files.

Each preset is the median of every vanilla chain of that type (root bone and tip bone), so Auto Swing starts
from values the game already uses. Limits are stored as (inward, outward) for the Z axis and (min, max) for the
X axis; vanilla bones face local +Y away from the body, which is where their bigger Z swing goes.
"""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class BoneValues:
    air_resistance: float
    water_resistance: float
    angle_z: tuple  # degrees, (toward the body, away from the body)
    angle_y: tuple  # degrees, (min, max) sideways
    collision_size: tuple  # (head, tail)
    friction_rate: float
    goal_strength: float
    inertial_mass: float
    local_gravity: float
    fall_speed_scale: float
    ground_hit: bool
    wind_affect: float


@dataclass(frozen=True)
class SwingType:
    label: str
    icon: str
    description: str
    # Chain or bone names matching this pattern are detected as this type.
    pattern: str
    root: BoneValues
    tip: BoneValues
    # Body parts this type collides with, matched against body bone names; None collides with anything.
    regions: tuple | None
    # Connect neighbouring chains of the group at every bone, like vanilla skirts and capes.
    connect: bool
    connection_radius: float = 0.2
    # Away-from-body is measured flat (ignoring height) for parts that hang around the body.
    flat: bool = True
    # Like vanilla, give each bone the body shapes within this many of its own lengths at rest, before testing
    # the animation. 0 only adds shapes where the animation test finds clipping.
    reach: float = 0.0


LOWER = ('hip', 'waist', 'pelvis', 'leg', 'thigh', 'knee', 'calf', 'shin', 'foot', 'toe')
TORSO = ('waist', 'bust', 'spine', 'chest', 'clavicle', 'neck')
ARMS = ('shoulder', 'arm', 'elbow', 'hand', 'wrist')
HEAD = ('head', 'neck')
ALL_REGIONS = tuple(sorted(set(LOWER + TORSO + ARMS + HEAD)))


def _v(air, water, z, y, size, friction, goal, mass, gravity, fall, ground, wind):
    return BoneValues(air, water, z, y, size, friction, goal, mass, gravity, fall, ground, wind)


SWING_TYPES = {
    'SKIRT': SwingType(
        'Skirt / Dress', 'MOD_CLOTH', 'Panels hanging around the hips, like Peach, Zelda and Rosalina. Medium weight: falls fast and settles quickly',
        r'skirt|dress|loincloth|kilt',
        _v(4.5, 0.0, (-10, 120), (-40, 30), (0.1, 0.2), 0.1, 100.0, 1.0, 1.0, 10.0, False, 0.0),
        _v(15.0, 0.05, (-10, 120), (-30, 30), (0.3, 0.3), 0.2, 20.0, 1.0, 1.0, 5.0, True, 0.3),
        LOWER, True, 0.2, reach=1.0),
    'CAPE': SwingType(
        'Cape / Mantle', 'MATCLOTH', 'Long cloth from the shoulders, like Marth, Ganondorf and Meta Knight. Heavy: slow, flows out behind',
        r'mantle|cape|cloak',
        _v(3.0, 0.0, (-95, 180), (-180, 180), (0.2, 0.3), 0.1, 750.0, 1.0, 1.0, 3.25, False, 0.2),
        _v(17.5, 0.0, (-180, 180), (-180, 180), (0.5, 0.5), 1.0, 80.0, 1.0, 0.97, 3.5, True, 0.5),
        ALL_REGIONS, True, 0.5, reach=2.0),
    'COAT': SwingType(
        'Coat / Vest Tails', 'MOD_CLOTH', 'Coat or vest flaps below the waist, like Dr. Mario and Robin. Heavy: stays close to the body',
        r'coat|vest|jacket|robe',
        _v(1.0, 0.0, (-10, 90), (-45, 45), (0.2, 0.3), 0.5, 100.0, 1.0, 1.0, 8.0, False, 0.0),
        _v(4.0, 0.0, (-15, 90), (-60, 60), (0.3, 0.35), 0.3, 50.0, 1.0, 1.0, 7.0, True, 0.2),
        LOWER, True, 0.1, reach=1.0),
    'SHIRTTAIL': SwingType(
        'Shirttail / Apron', 'MOD_CLOTH', 'Short flaps or aprons at the hips, like Link, Ike and Simon. Light: flaps freely',
        r'shirttail|apron|tunic|flap',
        _v(5.0, 0.0, (-10, 60), (-30, 30), (0.2, 0.2), 0.3, 50.0, 1.0, 1.0, 5.0, False, 0.2),
        _v(8.0, 0.0, (-60, 90), (-60, 60), (0.2, 0.3), 0.3, 5.0, 1.0, 0.8, 5.0, False, 0.2),
        LOWER, True, 0.2, reach=1.0),
    'HAIR': SwingType(
        'Hair', 'OUTLINER_DATA_CURVES', 'Bangs, ponytails and long hair, like Zelda, Palutena and Pyra. Floaty: drifts and bounces',
        r'hair|pias|ponytail|braid|bang|lock|tress',
        _v(5.0, 0.0, (-10, 30), (-30, 30), (0.3, 0.3), 0.3, 3.0, 1.0, 0.2, 1.0, False, 0.2),
        _v(5.0, 0.0, (-20, 40), (-30, 30), (0.3, 0.3), 0.3, 3.0, 1.0, 0.2, 1.0, False, 0.3),
        HEAD + TORSO + ('shoulder', 'arm', 'hip'), False, flat=False, reach=1.5),
    'TAIL': SwingType(
        'Tail', 'FORCE_CURVE', 'Stiff tails that hold their shape (vanilla data: Mythra). Weightless and stiff: barely droops',
        r'tail',
        _v(60.0, 1.0, (0, 60), (-10, 10), (0.1, 0.1), 0.3, 1500.0, 1.0, 0.0, 1.0, False, 0.2),
        _v(60.0, 1.0, (0, 20), (-40, 40), (0.1, 0.1), 0.3, 1500.0, 1.0, 0.0, 1.0, True, 0.2),
        LOWER, False, flat=False),
    'SCARF': SwingType(
        'Scarf / Ribbon', 'CURVE_PATH', 'Scarves, bandannas, headbands, ribbons and ties, like Snake and Pit. Floaty: trails and catches wind',
        r'scarf|bandanna|bandana|headband|ribbon|necktie|knot|sash',
        _v(10.0, 0.0, (-60, 80), (-80, 100), (0.3, 0.4), 0.3, 1.0, 1.0, 0.5, 1.5, False, 0.2),
        _v(10.0, 0.0, (-80, 90), (-120, 120), (0.5, 0.5), 1.0, 1.0, 1.0, 0.4, 1.5, False, 0.5),
        ALL_REGIONS, False, flat=False, reach=2.5),
    'SLEEVE': SwingType(
        'Sleeve', 'MOD_CLOTH', 'Loose sleeves and cuffs, like Link and Rosalina. Floaty but stiff: barely moves',
        r'sleeve|cuff',
        _v(60.0, 0.1, (-10, 30), (-10, 10), (0.2, 0.2), 0.3, 20.0, 1.0, 0.1, 1.0, False, 0.1),
        _v(60.0, 0.1, (-10, 30), (-10, 10), (0.2, 0.2), 0.3, 20.0, 1.0, 0.2, 1.0, False, 0.2),
        ARMS + TORSO + LOWER, False, flat=False, reach=2.0),
    'COLLAR': SwingType(
        'Collar / Hood', 'MOD_CLOTH', 'Stiff collars and hoods, like Cloud and Meta Knight. Light and stiff: barely moves',
        r'collar|hood',
        _v(8.0, 0.1, (-7.5, 22.5), (-15, 15), (0.5, 0.5), 0.3, 200.0, 0.1, 0.5, 1.0, False, 0.1),
        _v(3.0, 0.1, (-7.5, 22.5), (-15, 15), (0.5, 0.5), 0.3, 200.0, 0.1, 0.5, 1.0, False, 0.3),
        HEAD + TORSO, False, flat=False),
    'HAT': SwingType(
        'Hat', 'MOD_CLOTH', 'Floppy hats, like Link and Toon Link. Light and floaty: flops around',
        r'hat',
        _v(5.0, 0.0, (-70, 40), (-50, 50), (0.3, 0.5), 0.3, 50.0, 0.1, 0.2, 2.5, False, 0.2),
        _v(5.0, 0.0, (-100, 40), (-60, 60), (0.5, 0.5), 0.9, 30.0, 0.2, 0.4, 3.0, True, 0.2),
        HEAD + TORSO, False, flat=False, reach=2.5),
    'WING': SwingType(
        'Wing', 'MOD_PARTICLES', 'Feathers and wing tips, like Pit and Sephiroth. Floaty and stiff: holds its spread',
        r'wing|feather',
        _v(5.0, 0.0, (-50, 50), (-50, 90), (0.5, 0.5), 0.3, 150.0, 0.0, 0.1, 4.0, False, 0.3),
        _v(5.0, 0.0, (-50, 50), (-50, 90), (0.5, 0.5), 0.3, 140.0, 5.0, 0.1, 4.0, False, 0.3),
        (), False, flat=False),
    'ACCESSORY': SwingType(
        'Accessory', 'LINKED', 'Belts, straps, strings, chains and charms, like Cloud and Sora. Heavy: dangles and swings freely',
        r'belt|strap|string|necklace|chain|keychain|stethoscope|scabbard|hilt|bag|himo|pants|tassel|earring|charm',
        _v(5.0, 0.0, (-22.5, 65), (-90, 90), (0.3, 0.3), 0.3, 1.0, 1.0, 0.85, 1.0, False, 0.2),
        _v(5.0, 0.0, (-25, 70), (-90, 90), (0.35, 0.45), 0.3, 1.0, 1.0, 1.0, 1.0, False, 0.2),
        LOWER + TORSO + HEAD + ARMS, False, flat=False, reach=0.5),
    'JIGGLE': SwingType(
        'Jiggle', 'MOD_SOFT', 'Single soft bones that wobble in place (bust, slime, flames). Bouncy: wobbles and springs back',
        r'bust|breast|belly|slime|fire|jiggle|soft',
        _v(10.0, 0.0, (-45, 60), (-60, 60), (0.5, 0.5), 0.3, 1.0, 1.0, 1.0, 1.0, False, 0.8),
        _v(10.0, 0.0, (-45, 60), (-60, 60), (0.5, 0.5), 0.3, 1.0, 1.0, 1.0, 1.0, False, 0.8),
        (), False, flat=False),
    'CUSTOM': SwingType(
        'Custom (Collisions Only)', 'TOOL_SETTINGS', 'Keep your own physics values; only fix collisions',
        r'(?!)',
        _v(1.0, 1.0, (-180, 180), (-180, 180), (1.0, 1.0), 1.0, 1.0, 1.0, 1.0, 1.0, True, 1.0),
        _v(1.0, 1.0, (-180, 180), (-180, 180), (1.0, 1.0), 1.0, 1.0, 1.0, 1.0, 1.0, True, 1.0),
        None, False),
}

# Detection order matters: "shirttail" must win over "tail", "cape" over "hat".
DETECT_ORDER = ('SHIRTTAIL', 'SKIRT', 'CAPE', 'COAT', 'SLEEVE', 'COLLAR', 'HAIR', 'SCARF', 'TAIL', 'WING',
                'HAT', 'ACCESSORY', 'JIGGLE')
# Fallback by the bone the chain hangs from, when the name says nothing.
PARENT_HINTS = (
    (('head', 'neck'), 'HAIR'),
    (('hip', 'waist', 'pelvis'), 'SKIRT'),
    (('bust', 'clavicle', 'spine', 'chest'), 'CAPE'),
    (('shoulder', 'arm', 'hand', 'wrist'), 'SLEEVE'),
    (('leg', 'knee', 'foot'), 'ACCESSORY'),
)


def type_items():
    return [(key, kind.label, kind.description, kind.icon, number) for number, (key, kind) in enumerate(SWING_TYPES.items())]


def _name_words(name):
    """Lower-case words of a bone or chain name, whole and split at capitals:
    "S_HeadBand1" -> "s headband s head band", so both "headband" and "head" are word starts."""
    spaced = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', name)
    return ' '.join(re.sub(r'[^a-z]+', ' ', text.lower()).strip() for text in (name, spaced))


def detect_type(chain_name, start_bone_name, parent_name):
    # Keywords match at the start of a word, so "hat" finds "S_Hat1" but not "Chat", "lock" not "Block".
    text = f' {_name_words(chain_name)} {_name_words(start_bone_name)}'
    for key in DETECT_ORDER:
        if re.search(rf' (?:{SWING_TYPES[key].pattern})', text):
            return key
    # Run-together names like "backhair" still match inside a word; 3-letter keywords would misfire there.
    for key in DETECT_ORDER:
        if any(len(word) > 3 and word in text for word in SWING_TYPES[key].pattern.split('|')):
            return key
    parent = (parent_name or '').lower()
    for words, key in PARENT_HINTS:
        if any(word in parent for word in words):
            return key
    return 'CUSTOM'


def region_allows(swing_type, body_bone_name):
    regions = SWING_TYPES[swing_type].regions
    if regions is None:
        return True
    name = body_bone_name.lower()
    return any(word in name for word in regions)


def bone_values(swing_type, position, count):
    """Preset values for the bone at `position` of a chain with `count` bones, blended from root to tip."""
    kind = SWING_TYPES[swing_type]
    t = position / (count - 1) if count > 1 else 0.0
    def mix(a, b):
        if isinstance(a, tuple):
            return tuple(x + (y - x) * t for x, y in zip(a, b))
        if isinstance(a, bool):
            return b if t >= 0.5 else a
        return a + (b - a) * t
    return BoneValues(*(mix(getattr(kind.root, name), getattr(kind.tip, name)) for name in BoneValues.__dataclass_fields__))
