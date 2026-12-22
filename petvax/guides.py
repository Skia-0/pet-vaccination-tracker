"""Pet care guidelines: general, practical advice for owners.

This is general information only. Every page says so and points owners to
their vet for advice about their own animal.
"""
from flask import Blueprint, abort, render_template, request

from .utils import login_required

bp = Blueprint("guides", __name__, url_prefix="/guides")

ARTICLES = [
    {
        "slug": "vaccination-basics", "title": "Vaccination basics", "species": ["Dog", "Cat"],
        "summary": "Why vaccines matter, when boosters are due and how to keep proof.",
        "sections": [
            ("Why vaccinate", "Vaccines protect against serious diseases such as rabies, parvovirus, distemper "
             "and feline leukaemia. Rabies is fatal once signs appear and can pass to people, so keeping it up to date protects your family too."),
            ("Young animals", "Puppies and kittens usually need a series of shots over their first months, because the "
             "protection they get from their mother fades. Your vet sets the exact dates for your pet."),
            ("Boosters", "Protection fades over time. Many vaccines need a booster about every year, some less often. "
             "Record the next due date every time, which is what PetVax's reminders are built on."),
            ("Keep proof", "Boarding kennels, travel and some clinics ask for vaccination proof. Ask your vet to sign and stamp "
             "the passport page you can print from your pet's page."),
        ],
    },
    {
        "slug": "feeding-and-nutrition", "title": "Feeding and nutrition", "species": ["Dog", "Cat"],
        "summary": "Portions, schedules, foods to avoid and how to change diets safely.",
        "sections": [
            ("A complete diet", "Choose a food made for your pet's species and life stage (puppy or kitten, adult, senior) "
             "and follow the portion guide on the pack, adjusting to keep a healthy body shape. Cats are strict meat-eaters and should not be fed dog food."),
            ("Meal times", "Most adult dogs do well on two meals a day. Young puppies and kittens need smaller, more frequent meals. "
             "Fixed times help you notice when a pet stops eating. Set them up under Feeding schedule on your pet's page."),
            ("Foods to avoid", "Never feed chocolate, grapes and raisins, onions, garlic, alcohol, caffeine, or anything sweetened with xylitol. "
             "Cooked bones can splinter. If your pet eats something toxic, call a vet at once."),
            ("Changing food", "Switch gradually over 7 to 10 days, mixing more of the new food into the old each day. "
             "A sudden change often causes an upset stomach."),
            ("Water", "Fresh clean water should always be available, and more in hot weather."),
        ],
    },
    {
        "slug": "parasite-control", "title": "Fleas, ticks and worms", "species": ["Dog", "Cat"],
        "summary": "Keeping parasites off your pet and out of your home.",
        "sections": [
            ("Fleas and ticks", "Check your pet's coat regularly, especially after walks in long grass. Ticks can pass on serious blood "
             "diseases, so remove them promptly and ask your vet which preventive product suits your pet."),
            ("Worms", "Puppies and kittens are usually dewormed several times when young, then at intervals your vet recommends. "
             "Worms can cause weight loss, a dull coat and a swollen belly."),
            ("Safe products", "Use only products made for your pet's species and weight. Some dog flea treatments are poisonous to cats."),
        ],
    },
    {
        "slug": "grooming-and-hygiene", "title": "Grooming and hygiene", "species": ["Dog", "Cat"],
        "summary": "Coat, nails, ears and teeth.",
        "sections": [
            ("Coat", "Brush regularly. Short coats need it less, long coats may need it daily to prevent mats. "
             "Bathe dogs only when needed with a pet shampoo, since human shampoo can irritate their skin."),
            ("Nails and ears", "Trim nails when they start to click on the floor. Look in the ears now and then, "
             "and see a vet if you notice a bad smell, redness or lots of head shaking."),
            ("Teeth", "Dental disease is common. Brush with toothpaste made for pets, never human toothpaste, and "
             "mention bad breath or drooling to your vet."),
        ],
    },
    {
        "slug": "exercise-and-enrichment", "title": "Exercise and enrichment", "species": ["Dog", "Cat"],
        "summary": "Keeping your pet active and mentally busy.",
        "sections": [
            ("Dogs", "Most dogs need daily walks and play, and the amount depends on age and breed. Avoid hard exercise "
             "in the midday heat and always carry water."),
            ("Cats", "Short play sessions with toys that mimic prey, climbing spaces and scratching posts keep indoor cats healthy and calm."),
            ("Boredom", "A bored pet may chew, dig, bark or scratch furniture. More exercise and puzzle feeders often help."),
        ],
    },
    {
        "slug": "when-to-see-a-vet", "title": "When to see a vet", "species": ["Dog", "Cat"],
        "summary": "Warning signs that should not wait.",
        "sections": [
            ("Go the same day", "Difficulty breathing, collapse, seizures, repeated vomiting, a swollen hard belly, pale gums, "
             "heavy bleeding, suspected poisoning, a hit by a vehicle, or a male cat straining to pass urine."),
            ("Do not wait long", "Not eating or drinking for a day, diarrhoea lasting more than a day or with blood, "
             "limping, sudden changes in behaviour, or a wound that looks infected."),
            ("Routine visits", "A yearly check-up lets your vet catch problems early and keep vaccinations on schedule."),
        ],
    },
    {
        "slug": "first-aid-and-emergencies", "title": "First aid and emergencies", "species": ["Dog", "Cat"],
        "summary": "What to do while you get to the vet.",
        "sections": [
            ("Be ready", "Save your vet's number and the nearest emergency clinic in your phone. Phone ahead so they can prepare."),
            ("Bleeding", "Press a clean cloth firmly on the wound and keep pressing while you travel. Do not remove the cloth to check."),
            ("Heatstroke", "Move the pet to shade, offer small sips of water and cool the body with lukewarm (not ice-cold) water, then go to a vet."),
            ("Never give human medicine", "Paracetamol and ibuprofen can be deadly to cats and dangerous to dogs. Only give medicine your vet has prescribed."),
        ],
    },
    {
        "slug": "id-and-neutering", "title": "Microchips, ID and neutering", "species": ["Dog", "Cat"],
        "summary": "Getting a lost pet home and planning for litters.",
        "sections": [
            ("Identification", "A collar tag with your phone number and a microchip give a lost pet the best chance of coming home. "
             "Add the microchip number to your pet's profile and keep your details up to date."),
            ("Neutering", "Neutering prevents unplanned litters and can reduce some health and behaviour problems. "
             "Ask your vet about the best age for your pet."),
        ],
    },
]


@bp.route("")
@login_required
def index():
    species = request.args.get("species", "")
    items = [a for a in ARTICLES if not species or species in a["species"]]
    return render_template("guides.html", articles=items, species=species)


@bp.route("/<slug>")
@login_required
def article(slug):
    for a in ARTICLES:
        if a["slug"] == slug:
            return render_template("guide_detail.html", article=a)
    abort(404)
