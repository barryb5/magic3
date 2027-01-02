; === Adarkar Wastes ===
; {T}: Add {C}.
; {T}: Add {W} or {U}. This land deals 1 damage to you.

(deffacts adarkar-wastes
   (taps-for (card adarkar-wastes) (mana C))
   (taps-for (card adarkar-wastes) (mana W U) (ability pain)))

; === Aetherize ===
; Return all attacking creatures to their owner's hand.

(defrule aetherize-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card aetherize))
   (permanent (id ?all) (attacking ?all-attacking) (types $?all-types) (left FALSE))
   (test (and (neq ?all-attacking nil) (member$ Creature ?all-types)))
   =>
   (assert (todo (action move) (object ?all) (to hand))))

; === Akroma's Will ===
; Choose one. If you control a commander as you cast this spell, you may choose both instead.
; • Creatures you control gain flying, vigilance, and double strike until end of turn.
; • Creatures you control gain lifelink, indestructible, and protection from each color until end of turn.

(deffacts akromas-will
   (modes (card akromas-will) (min 1) (max 1))
   (mode (card akromas-will) (number 1) (text "Creatures you control gain flying, vigilance, and double strike until end of turn"))
   (mode (card akromas-will) (number 2) (text "Creatures you control gain lifelink, indestructible, and protection from each color until end of turn")))

(defrule akromas-will-1
   ?action <- (action (action cast) (card akromas-will) (player ?c) (most nil))
   (exists (permanent (id ?n) (commander ?n-commander) (controller ?n-controller) (left FALSE)) (test (and (eq ?n-controller ?c) (eq ?n-commander TRUE))))
   =>
   (modify ?action (most 2)))

(defrule akromas-will-spell-mode-1
   (declare (salience -1))
   (resolving (ability spell) (card akromas-will) (modes $? 1 $?))
   =>
   (assert (todo (action then) (ability akromas-will-spell-mode-1))))

(defrule akromas-will-spell-does-1
   (declare (salience -1))
   (resolving (ability akromas-will-spell-mode-1) (controller ?c) (timestamp ?t))
   (permanent (id ?all) (controller ?all-controller) (types $?all-types) (left FALSE))
   (test (and (eq ?all-controller ?c) (member$ Creature ?all-types)))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?all)
                   (operations layer 6 add-keywords flying vigilance double-strike))))

(defrule akromas-will-spell-mode-2
   (declare (salience -2))
   (resolving (ability spell) (card akromas-will) (modes $? 2 $?))
   =>
   (assert (todo (action then) (ability akromas-will-spell-mode-2))))

(defrule akromas-will-spell-does-2
   (declare (salience -1))
   (resolving (ability akromas-will-spell-mode-2) (controller ?c) (timestamp ?t))
   (permanent (id ?all) (controller ?all-controller) (types $?all-types) (left FALSE))
   (test (and (eq ?all-controller ?c) (member$ Creature ?all-types)))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?all)
                   (operations layer 6 add-keywords lifelink indestructible protection-from-W protection-from-U protection-from-B protection-from-R protection-from-G))))

; === Ancient Tomb ===
; {T}: Add {C}{C}. This land deals 2 damage to you.

(deffacts ancient-tomb
   (taps-for (card ancient-tomb) (mana CC) (ability pain-2)))

; === Arcane Signet ===
; {T}: Add one mana of any color in your commander's color identity.

(defrule arcane-signet-1
   (choosing (player ?c))
   (permanent (id ?self) (card arcane-signet) (controller ?c) (left FALSE))
   (player (id ?c) (identity ?first $?rest))
   =>
   (assert (action (player ?c) (object ?self) (card arcane-signet) (action mana) (tap TRUE) (adds ?first ?rest))))

; === Ashnod's Altar ===
; Sacrifice a creature: Add {C}{C}.

(deffacts ashnods-altar
   (object-cost (ability ashnods-altar-1-cost) (does sacrifice) (count 1)))

(defrule ashnods-altar-1-cost-choices
   (picking (id ?id) (ability ashnods-altar-1-cost) (controller ?c) (source ?self))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (member$ Creature ?p-types) (eq ?p-controller ?c)))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule ashnods-altar-2
   (choosing (player ?c))
   (permanent (id ?self) (card ashnods-altar) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card ashnods-altar) (action mana) (pay-with ashnods-altar-1-cost) (adds CC))))

; === Austere Command ===
; Choose two —
; • Destroy all artifacts.
; • Destroy all enchantments.
; • Destroy all creatures with mana value 3 or less.
; • Destroy all creatures with mana value 4 or greater.

(deffacts austere-command
   (modes (card austere-command) (min 2) (max 2))
   (mode (card austere-command) (number 1) (text "Destroy all artifacts"))
   (mode (card austere-command) (number 2) (text "Destroy all enchantments"))
   (mode (card austere-command) (number 3) (text "Destroy all creatures with mana value 3 or less"))
   (mode (card austere-command) (number 4) (text "Destroy all creatures with mana value 4 or greater")))

(defrule austere-command-spell-mode-1
   (declare (salience -1))
   (resolving (ability spell) (card austere-command) (modes $? 1 $?))
   =>
   (assert (todo (action then) (ability austere-command-spell-mode-1))))

(defrule austere-command-spell-does-1
   (declare (salience -1))
   (resolving (ability austere-command-spell-mode-1))
   (permanent (id ?all) (types $?all-types) (left FALSE))
   (test (member$ Artifact ?all-types))
   =>
   (assert (todo (action destroy) (object ?all))))

(defrule austere-command-spell-mode-2
   (declare (salience -2))
   (resolving (ability spell) (card austere-command) (modes $? 2 $?))
   =>
   (assert (todo (action then) (ability austere-command-spell-mode-2))))

(defrule austere-command-spell-does-2
   (declare (salience -1))
   (resolving (ability austere-command-spell-mode-2))
   (permanent (id ?all) (types $?all-types) (left FALSE))
   (test (member$ Enchantment ?all-types))
   =>
   (assert (todo (action destroy) (object ?all))))

(defrule austere-command-spell-mode-3
   (declare (salience -3))
   (resolving (ability spell) (card austere-command) (modes $? 3 $?))
   =>
   (assert (todo (action then) (ability austere-command-spell-mode-3))))

(defrule austere-command-spell-does-3
   (declare (salience -1))
   (resolving (ability austere-command-spell-mode-3))
   (permanent (id ?all) (mana-value ?all-mana-value) (types $?all-types) (left FALSE))
   (test (and (<= ?all-mana-value 3) (member$ Creature ?all-types)))
   =>
   (assert (todo (action destroy) (object ?all))))

(defrule austere-command-spell-mode-4
   (declare (salience -4))
   (resolving (ability spell) (card austere-command) (modes $? 4 $?))
   =>
   (assert (todo (action then) (ability austere-command-spell-mode-4))))

(defrule austere-command-spell-does-4
   (declare (salience -1))
   (resolving (ability austere-command-spell-mode-4))
   (permanent (id ?all) (mana-value ?all-mana-value) (types $?all-types) (left FALSE))
   (test (and (>= ?all-mana-value 4) (member$ Creature ?all-types)))
   =>
   (assert (todo (action destroy) (object ?all))))

; === Avenger of Zendikar ===
; When this creature enters, create a 0/1 green Plant creature token for each land you control.
; Landfall — Whenever a land you control enters, you may put a +1/+1 counter on each Plant creature you control.

(defrule avenger-of-zendikar-1-does-1
   (declare (salience -1))
   (resolving (ability avenger-of-zendikar-1) (controller ?c))
   =>
   (if (> (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Land ?f:types) (eq ?f:left FALSE)))) 0) then (assert (todo (action create-token) (player ?c) (count (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Land ?f:types) (eq ?f:left FALSE))))) (name "Plant") (types Creature) (subtypes Plant) (colors G) (power 0) (toughness 1)))))

(defrule avenger-of-zendikar-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card avenger-of-zendikar) (controller ?c))
   =>
   (assert (trigger-pending (ability avenger-of-zendikar-1) (source ?self) (controller ?c) (event ?event))))

(defrule avenger-of-zendikar-2-does-1
   (declare (salience -1))
   (resolving (ability avenger-of-zendikar-2) (controller ?c))
   =>
   (assert (todo (action offer) (player ?c) (ability avenger-of-zendikar-2-step-2)
                 (reason "Put a +1/+1 counter on each Plant creature you control?"))))

(defrule avenger-of-zendikar-2-does-2
   (declare (salience -1))
   (resolving (ability avenger-of-zendikar-2-step-2) (controller ?c))
   (permanent (id ?all) (controller ?all-controller) (subtypes $?all-subtypes) (types $?all-types) (left FALSE))
   (test (and (eq ?all-controller ?c) (member$ Creature ?all-types) (member$ Plant ?all-subtypes)))
   =>
   (assert (todo (action add-counters) (object ?all) (counters +1/+1 1))))

(defrule avenger-of-zendikar-2-trigger
   (happened (id ?event) (action enter-battlefield) (object ?e))
   (permanent (id ?self) (card avenger-of-zendikar) (controller ?c))
   (permanent (id ?e) (controller ?e-controller) (types $?e-types))
   (test (and (eq ?e-controller ?c) (member$ Land ?e-types)))
   =>
   (assert (trigger-pending (ability avenger-of-zendikar-2) (source ?self) (controller ?c) (event ?event))))

; === Bala Ged Recovery ===
; Return target card from your graveyard to your hand.

(deffacts bala-ged-recovery
   (needs-target (card bala-ged-recovery) (slot 1) (min 1) (max 1)))

(defrule bala-ged-recovery-spell-target-1-0
   (picking (id ?id) (ability spell) (card bala-ged-recovery) (controller ?c))
   (zone-card (id ?p) (owner ?p-owner) (zone ?p-zone))
   (test (and (eq ?p-zone graveyard) (eq ?p-owner ?c)))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule bala-ged-recovery-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card bala-ged-recovery))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action move) (object ?t1) (to hand))))

; === Bala Ged Sanctuary ===
; This land enters tapped.
; {T}: Add {G}.

(deffacts bala-ged-sanctuary
   (enters-tapped (card bala-ged-sanctuary))
   (taps-for (card bala-ged-sanctuary) (mana G)))

; === Beast Within ===
; Destroy target permanent. Its controller creates a 3/3 green Beast creature token.

(deffacts beast-within
   (needs-target (card beast-within) (slot 1) (min 1) (max 1)))

(defrule beast-within-spell-target-1-0
   (picking (id ?id) (ability spell) (card beast-within))
   (permanent (id ?p) (left FALSE))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule beast-within-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card beast-within))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action destroy) (object ?t1))))

(defrule beast-within-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card beast-within))
   (target (slot 1) (object ?t1&~nil))
   (permanent (id ?t1) (controller ?o1-controller))
   =>
   (assert (todo (action create-token) (player ?o1-controller) (count 1) (name "Beast") (types Creature) (subtypes Beast) (colors G) (power 3) (toughness 3))))

; === Beastmaster Ascension ===
; Whenever a creature you control attacks, you may put a quest counter on this enchantment.
; As long as this enchantment has seven or more quest counters on it, creatures you control get +5/+5.

(defrule beastmaster-ascension-1-does-1
   (declare (salience -1))
   (resolving (ability beastmaster-ascension-1) (controller ?c))
   =>
   (assert (todo (action offer) (player ?c) (ability beastmaster-ascension-1-step-2)
                 (reason "Put a quest counter on this?"))))

(defrule beastmaster-ascension-1-does-2
   (declare (salience -1))
   (resolving (ability beastmaster-ascension-1-step-2) (source ?self))
   =>
   (assert (todo (action add-counters) (object ?self) (counters quest 1))))

(defrule beastmaster-ascension-1-trigger
   (happened (id ?event) (action attack) (object ?e))
   (permanent (id ?self) (card beastmaster-ascension) (controller ?c))
   (permanent (id ?e) (controller ?e-controller) (types $?e-types))
   (test (and (eq ?e-controller ?c) (member$ Creature ?e-types)))
   =>
   (assert (trigger-pending (ability beastmaster-ascension-1) (source ?self) (controller ?c) (event ?event))))

(defrule beastmaster-ascension-2
   (logical (permanent (id ?self) (prints beastmaster-ascension) (controller ?c) (timestamp ?t) (left FALSE))
            (permanent (id ?self) (counters $?had))
            (test (>= (counter-count quest ?had) 7)))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects controller you types Creature)
                   (operations layer 7c power 5 toughness 5))))

; === Black Panther, Hope Enduring ===
; Flash
; Double strike
; Prevent all damage that would be dealt to Black Panther.
; Whenever Black Panther deals combat damage to a player, draw a card.

(defrule black-panther-hope-enduring-1
   (permanent (id ?self) (card black-panther-hope-enduring) (controller ?c) (left FALSE))
   ?line <- (todo (action damage) (object ?self))
   =>
   (retract ?line))

(defrule black-panther-hope-enduring-2-does-1
   (declare (salience -1))
   (resolving (ability black-panther-hope-enduring-2) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule black-panther-hope-enduring-2-trigger
   (permanent (id ?self) (card black-panther-hope-enduring) (controller ?c))
   (happened (id ?event) (action damage) (combat TRUE) (source ?self) (player ?hit&~nil) (amount ?much))
   =>
   (assert (trigger-pending (ability black-panther-hope-enduring-2) (source ?self) (controller ?c) (event ?event))))

; === Blood Artist ===
; Whenever this creature or another creature dies, target player loses 1 life and you gain 1 life.

(deffacts blood-artist
   (needs-target (ability blood-artist-1) (slot 1) (min 1) (max 1)))

(defrule blood-artist-1-target-1-player
   (picking (id ?id) (ability blood-artist-1))
   (player (id ?p))
   =>
   (assert (may-pick (for ?id) (slot 1) (player ?p))))

(defrule blood-artist-1-does-1
   (declare (salience -1))
   (resolving (ability blood-artist-1))
   (target (slot 1) (player ?t1&~nil))
   =>
   (assert (todo (action lose-life) (player ?t1) (amount 1))))

(defrule blood-artist-1-does-2
   (declare (salience -2))
   (resolving (ability blood-artist-1) (controller ?c))
   =>
   (assert (todo (action gain-life) (player ?c) (amount 1))))

(defrule blood-artist-1-trigger
   (happened (id ?event) (from battlefield) (to graveyard) (was ?e) (object ?gone))
   (permanent (id ?self) (card blood-artist) (controller ?c))
   (permanent (id ?e))
   (test (or (eq ?e ?self) (any-factp ((?f permanent)) (and (eq ?f:id ?e) (and (member$ Creature ?f:types) TRUE)))))
   (permanent (id ?e) (types $? Creature $?))
   =>
   (assert (trigger-pending (ability blood-artist-1) (source ?self) (controller ?c) (event ?event))))

; === Body of Knowledge ===
; Body of Knowledge's power and toughness are each equal to the number of cards in your hand.
; You have no maximum hand size.
; Whenever this creature is dealt damage, draw that many cards.

(deffacts body-of-knowledge
   (grants (card body-of-knowledge) (what hand-size) (amount 1)))

(defrule body-of-knowledge-1
   (logical (permanent (id ?self) (prints body-of-knowledge) (controller ?c) (timestamp ?t) (left FALSE))
            (player (id ?c) (hand ?hand)))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects ?self)
                   (operations layer 7a add-power ?hand add-toughness ?hand))))

(defrule body-of-knowledge-2-does-1
   (declare (salience -1))
   (resolving (ability body-of-knowledge-2) (controller ?c) (about ?about))
   =>
   (if (> ?about 0) then (assert (todo (action draw) (player ?c) (count ?about)))))

(defrule body-of-knowledge-2-trigger
   (happened (id ?event) (action damage) (object ?self) (amount ?much))
   (permanent (id ?self) (card body-of-knowledge) (controller ?c))
   =>
   (assert (trigger-pending (ability body-of-knowledge-2) (source ?self) (controller ?c) (event ?event) (about ?much))))

; === Boros Charm ===
; Choose one —
; • Boros Charm deals 4 damage to target player or planeswalker.
; • Permanents you control gain indestructible until end of turn.
; • Target creature gains double strike until end of turn.

(deffacts boros-charm
   (modes (card boros-charm) (min 1) (max 1))
   (mode (card boros-charm) (number 1) (text "It deals 4 damage to target player or planeswalker"))
   (needs-target (card boros-charm) (mode 1) (slot 1) (min 1) (max 1))
   (mode (card boros-charm) (number 2) (text "Permanents you control gain indestructible until end of turn"))
   (mode (card boros-charm) (number 3) (text "Target creature gains double strike until end of turn"))
   (needs-target (card boros-charm) (mode 3) (slot 2) (min 1) (max 1)))

(defrule boros-charm-spell-mode-1
   (declare (salience -1))
   (resolving (ability spell) (card boros-charm) (modes $? 1 $?))
   =>
   (assert (todo (action then) (ability boros-charm-spell-mode-1))))

(defrule boros-charm-spell-target-1-0
   (picking (id ?id) (ability spell) (card boros-charm) (mode 1))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (member$ Planeswalker ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule boros-charm-spell-target-1-player
   (picking (id ?id) (ability spell) (card boros-charm) (mode 1))
   (player (id ?p))
   =>
   (assert (may-pick (for ?id) (slot 1) (player ?p))))

(defrule boros-charm-spell-does-1
   (declare (salience -1))
   (resolving (ability boros-charm-spell-mode-1) (source ?self))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action damage) (source ?self) (object ?t1) (amount 4))))

(defrule boros-charm-spell-does-2
   (declare (salience -2))
   (resolving (ability boros-charm-spell-mode-1) (source ?self))
   (target (slot 1) (player ?t1&~nil))
   =>
   (assert (todo (action damage) (source ?self) (player ?t1) (amount 4))))

(defrule boros-charm-spell-mode-2
   (declare (salience -2))
   (resolving (ability spell) (card boros-charm) (modes $? 2 $?))
   =>
   (assert (todo (action then) (ability boros-charm-spell-mode-2))))

(defrule boros-charm-spell-does-3
   (declare (salience -1))
   (resolving (ability boros-charm-spell-mode-2) (controller ?c) (timestamp ?t))
   (permanent (id ?all) (controller ?all-controller) (left FALSE))
   (test (eq ?all-controller ?c))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?all)
                   (operations layer 6 add-keywords indestructible))))

(defrule boros-charm-spell-mode-3
   (declare (salience -3))
   (resolving (ability spell) (card boros-charm) (modes $? 3 $?))
   =>
   (assert (todo (action then) (ability boros-charm-spell-mode-3))))

(defrule boros-charm-spell-target-2-0
   (picking (id ?id) (ability spell) (card boros-charm) (mode 3))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (member$ Creature ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 2) (object ?p))))

(defrule boros-charm-spell-does-4
   (declare (salience -1))
   (resolving (ability boros-charm-spell-mode-3) (timestamp ?t))
   (target (slot 2) (object ?t2&~nil))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?t2)
                   (operations layer 6 add-keywords double-strike))))

; === Bountiful Promenade ===
; This land enters tapped unless you have two or more opponents.
; {T}: Add {G} or {W}.

(deffacts bountiful-promenade
   (taps-for (card bountiful-promenade) (mana G W)))

(defrule bountiful-promenade-1
   (entering (line ?line) (object ?self) (card bountiful-promenade) (controller ?c))
   (not (and (player (id ?a&~?c)) (player (id ?b&~?c&~?a))))
   =>
   (propose-tapped ?line))

; === Brushland ===
; {T}: Add {C}.
; {T}: Add {G} or {W}. This land deals 1 damage to you.

(deffacts brushland
   (taps-for (card brushland) (mana C))
   (taps-for (card brushland) (mana G W) (ability pain)))

; === Collective Resistance ===
; Escalate {G} (Pay this cost for each mode chosen beyond the first.)
; Choose one or more —
; • Destroy target artifact.
; • Destroy target enchantment.
; • Target creature gains hexproof and indestructible until end of turn.

(deffacts collective-resistance
   (modes (card collective-resistance) (min 1) (max 3) (extra-cost G))
   (mode (card collective-resistance) (number 1) (text "Destroy target artifact"))
   (needs-target (card collective-resistance) (mode 1) (slot 1) (min 1) (max 1))
   (mode (card collective-resistance) (number 2) (text "Destroy target enchantment"))
   (needs-target (card collective-resistance) (mode 2) (slot 2) (min 1) (max 1))
   (mode (card collective-resistance) (number 3) (text "Target creature gains hexproof and indestructible until end of turn"))
   (needs-target (card collective-resistance) (mode 3) (slot 3) (min 1) (max 1)))

(defrule collective-resistance-spell-mode-1
   (declare (salience -1))
   (resolving (ability spell) (card collective-resistance) (modes $? 1 $?))
   =>
   (assert (todo (action then) (ability collective-resistance-spell-mode-1))))

(defrule collective-resistance-spell-target-1-0
   (picking (id ?id) (ability spell) (card collective-resistance) (mode 1))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (member$ Artifact ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule collective-resistance-spell-does-1
   (declare (salience -1))
   (resolving (ability collective-resistance-spell-mode-1))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action destroy) (object ?t1))))

(defrule collective-resistance-spell-mode-2
   (declare (salience -2))
   (resolving (ability spell) (card collective-resistance) (modes $? 2 $?))
   =>
   (assert (todo (action then) (ability collective-resistance-spell-mode-2))))

(defrule collective-resistance-spell-target-2-0
   (picking (id ?id) (ability spell) (card collective-resistance) (mode 2))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (member$ Enchantment ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 2) (object ?p))))

(defrule collective-resistance-spell-does-2
   (declare (salience -1))
   (resolving (ability collective-resistance-spell-mode-2))
   (target (slot 2) (object ?t2&~nil))
   =>
   (assert (todo (action destroy) (object ?t2))))

(defrule collective-resistance-spell-mode-3
   (declare (salience -3))
   (resolving (ability spell) (card collective-resistance) (modes $? 3 $?))
   =>
   (assert (todo (action then) (ability collective-resistance-spell-mode-3))))

(defrule collective-resistance-spell-target-3-0
   (picking (id ?id) (ability spell) (card collective-resistance) (mode 3))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (member$ Creature ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 3) (object ?p))))

(defrule collective-resistance-spell-does-3
   (declare (salience -1))
   (resolving (ability collective-resistance-spell-mode-3) (timestamp ?t))
   (target (slot 3) (object ?t3&~nil))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?t3)
                   (operations layer 6 add-keywords hexproof indestructible))))

; === Command Tower ===
; {T}: Add one mana of any color in your commander's color identity.

(deffacts command-tower
   (could-produce (card command-tower) (identity TRUE)))

(defrule command-tower-1
   (choosing (player ?c))
   (permanent (id ?self) (card command-tower) (controller ?c) (left FALSE))
   (player (id ?c) (identity ?first $?rest))
   =>
   (assert (action (player ?c) (object ?self) (card command-tower) (action mana) (tap TRUE) (adds ?first ?rest))))

; === Counterspell ===
; Counter target spell.

(deffacts counterspell
   (needs-target (card counterspell) (slot 1) (min 1) (max 1)))

(defrule counterspell-spell-target-1-0
   (picking (id ?id) (ability spell) (card counterspell))
   (stack-item (id ?p) (card ?p-card))
   (test (neq ?p-card nil))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule counterspell-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card counterspell))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action counter) (object ?t1))))

; === Craterhoof Behemoth ===
; Haste
; When this creature enters, creatures you control gain trample and get +X/+X until end of turn, where X is the number of creatures you control.

(defrule craterhoof-behemoth-1-does-1
   (declare (salience -1))
   (resolving (ability craterhoof-behemoth-1) (controller ?c) (timestamp ?t))
   (permanent (id ?all) (controller ?all-controller) (types $?all-types) (left FALSE))
   (test (and (eq ?all-controller ?c) (member$ Creature ?all-types)))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?all)
                   (operations layer 6 add-keywords trample layer 7c power (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Creature ?f:types) (eq ?f:left FALSE)))) toughness (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Creature ?f:types) (eq ?f:left FALSE))))))))

(defrule craterhoof-behemoth-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card craterhoof-behemoth) (controller ?c))
   =>
   (assert (trigger-pending (ability craterhoof-behemoth-1) (source ?self) (controller ?c) (event ?event))))

; === Cryptic Command ===
; Choose two —
; • Counter target spell.
; • Return target permanent to its owner's hand.
; • Tap all creatures your opponents control.
; • Draw a card.

(deffacts cryptic-command
   (modes (card cryptic-command) (min 2) (max 2))
   (mode (card cryptic-command) (number 1) (text "Counter target spell"))
   (needs-target (card cryptic-command) (mode 1) (slot 1) (min 1) (max 1))
   (mode (card cryptic-command) (number 2) (text "Return target permanent to its owner's hand"))
   (needs-target (card cryptic-command) (mode 2) (slot 2) (min 1) (max 1))
   (mode (card cryptic-command) (number 3) (text "Tap all creatures your opponents control"))
   (mode (card cryptic-command) (number 4) (text "Draw a card")))

(defrule cryptic-command-spell-mode-1
   (declare (salience -1))
   (resolving (ability spell) (card cryptic-command) (modes $? 1 $?))
   =>
   (assert (todo (action then) (ability cryptic-command-spell-mode-1))))

(defrule cryptic-command-spell-target-1-0
   (picking (id ?id) (ability spell) (card cryptic-command) (mode 1))
   (stack-item (id ?p) (card ?p-card))
   (test (neq ?p-card nil))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule cryptic-command-spell-does-1
   (declare (salience -1))
   (resolving (ability cryptic-command-spell-mode-1))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action counter) (object ?t1))))

(defrule cryptic-command-spell-mode-2
   (declare (salience -2))
   (resolving (ability spell) (card cryptic-command) (modes $? 2 $?))
   =>
   (assert (todo (action then) (ability cryptic-command-spell-mode-2))))

(defrule cryptic-command-spell-target-2-0
   (picking (id ?id) (ability spell) (card cryptic-command) (mode 2))
   (permanent (id ?p) (left FALSE))
   =>
   (assert (may-pick (for ?id) (slot 2) (object ?p))))

(defrule cryptic-command-spell-does-2
   (declare (salience -1))
   (resolving (ability cryptic-command-spell-mode-2))
   (target (slot 2) (object ?t2&~nil))
   =>
   (assert (todo (action move) (object ?t2) (to hand))))

(defrule cryptic-command-spell-mode-3
   (declare (salience -3))
   (resolving (ability spell) (card cryptic-command) (modes $? 3 $?))
   =>
   (assert (todo (action then) (ability cryptic-command-spell-mode-3))))

(defrule cryptic-command-spell-does-3
   (declare (salience -1))
   (resolving (ability cryptic-command-spell-mode-3) (controller ?c))
   (permanent (id ?all) (controller ?all-controller) (types $?all-types) (left FALSE))
   (test (and (neq ?all-controller ?c) (member$ Creature ?all-types)))
   =>
   (assert (todo (action tap) (object ?all))))

(defrule cryptic-command-spell-mode-4
   (declare (salience -4))
   (resolving (ability spell) (card cryptic-command) (modes $? 4 $?))
   =>
   (assert (todo (action then) (ability cryptic-command-spell-mode-4))))

(defrule cryptic-command-spell-does-4
   (declare (salience -1))
   (resolving (ability cryptic-command-spell-mode-4) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

; === Cyclonic Rift ===
; Return target nonland permanent you don't control to its owner's hand.
; Overload {6}{U} (You may cast this spell for its overload cost. If you do, change "target" in its text to "each.")

(deffacts cyclonic-rift
   (needs-target (card cyclonic-rift) (slot 1) (min 1) (max 1) (without overload))
   (cast-option (card cyclonic-rift) (name overload) (cost 6 U) (instead TRUE)))

(defrule cyclonic-rift-spell-target-1-0
   (picking (id ?id) (ability spell) (card cyclonic-rift) (controller ?c))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (neq ?p-controller ?c) (not (member$ Land ?p-types))))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule cyclonic-rift-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card cyclonic-rift))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action move) (object ?t1) (to hand))))

(defrule cyclonic-rift-overload
   (resolving (ability spell) (card cyclonic-rift) (paid overload))
   =>
   (assert (todo (action then) (ability cyclonic-rift-overload))))

(defrule cyclonic-rift-overload-does-1
   (declare (salience -1))
   (resolving (ability cyclonic-rift-overload) (controller ?c))
   (permanent (id ?all) (controller ?all-controller) (types $?all-types) (left FALSE))
   (test (and (neq ?all-controller ?c) (not (member$ Land ?all-types))))
   =>
   (assert (todo (action move) (object ?all) (to hand))))

; === Damnation ===
; Destroy all creatures. They can't be regenerated.

(defrule damnation-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card damnation))
   (permanent (id ?all) (types $?all-types) (left FALSE))
   (test (member$ Creature ?all-types))
   =>
   (assert (todo (action destroy) (regenerate FALSE) (object ?all))))

; === Demonic Tutor ===
; Search your library for a card, put that card into your hand, then shuffle.

(defrule demonic-tutor-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card demonic-tutor) (controller ?c))
   =>
   (assert (todo (action search) (player ?c) (count 1)  (to hand))))

; === Dreamroot Cascade ===
; This land enters tapped unless you control two or more other lands.
; {T}: Add {G} or {U}.

(deffacts dreamroot-cascade
   (taps-for (card dreamroot-cascade) (mana G U)))

(defrule dreamroot-cascade-1
   (entering (line ?line) (object ?self) (card dreamroot-cascade) (controller ?c))
   (not (exists (permanent (id ?n1) (controller ?n1-controller) (types $?n1-types) (left FALSE)) (test (and (eq ?n1-controller ?c) (neq ?n1 ?self) (member$ Land ?n1-types))) (permanent (id ?n2) (controller ?n2-controller) (types $?n2-types) (left FALSE)) (test (and (eq ?n2-controller ?c) (neq ?n2 ?self) (member$ Land ?n2-types))) (test (< ?n1 ?n2))))
   =>
   (propose-tapped ?line))

; === Elesh Norn, Grand Cenobite ===
; Vigilance
; Other creatures you control get +2/+2.
; Creatures your opponents control get -2/-2.

(defrule elesh-norn-grand-cenobite-1
   (logical (permanent (id ?self) (prints elesh-norn-grand-cenobite) (controller ?c) (timestamp ?t) (left FALSE)))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects controller you other TRUE types Creature)
                   (operations layer 7c power 2 toughness 2))))

(defrule elesh-norn-grand-cenobite-2
   (logical (permanent (id ?self) (prints elesh-norn-grand-cenobite) (controller ?c) (timestamp ?t) (left FALSE)))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects controller opponent types Creature)
                   (operations layer 7c power -2 toughness -2))))

; === Elvish Archdruid ===
; Other Elf creatures you control get +1/+1.
; {T}: Add {G} for each Elf you control.

(defrule elvish-archdruid-1
   (logical (permanent (id ?self) (prints elvish-archdruid) (controller ?c) (timestamp ?t) (left FALSE)))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects controller you other TRUE types Creature subtypes Elf)
                   (operations layer 7c power 1 toughness 1))))

(defrule elvish-archdruid-2
   (choosing (player ?c))
   (permanent (id ?self) (card elvish-archdruid) (controller ?c) (left FALSE))
   (test (> (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Elf ?f:subtypes) (eq ?f:left FALSE)))) 0))
   =>
   (assert (action (player ?c) (object ?self) (card elvish-archdruid) (action mana) (tap TRUE) (adds (mana-times G (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Elf ?f:subtypes) (eq ?f:left FALSE)))))))))

; === Eternal Witness ===
; When this creature enters, you may return target card from your graveyard to your hand.

(deffacts eternal-witness
   (needs-target (ability eternal-witness-1) (slot 1) (min 1) (max 1)))

(defrule eternal-witness-1-does-1
   (declare (salience -1))
   (resolving (ability eternal-witness-1) (controller ?c))
   =>
   (assert (todo (action offer) (player ?c) (ability eternal-witness-1-step-2)
                 (reason "Return target card from your graveyard to your hand?"))))

(defrule eternal-witness-1-target-1-0
   (picking (id ?id) (ability eternal-witness-1) (controller ?c))
   (zone-card (id ?p) (owner ?p-owner) (zone ?p-zone))
   (test (and (eq ?p-zone graveyard) (eq ?p-owner ?c)))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule eternal-witness-1-does-2
   (declare (salience -1))
   (resolving (ability eternal-witness-1-step-2))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action move) (object ?t1) (to hand))))

(defrule eternal-witness-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card eternal-witness) (controller ?c))
   =>
   (assert (trigger-pending (ability eternal-witness-1) (source ?self) (controller ?c) (event ?event))))

; === Evolution Witness ===
; {1}{G}: Adapt 2. (If this creature has no +1/+1 counters on it, put two +1/+1 counters on it.)
; Whenever one or more +1/+1 counters are put on this creature, return target permanent card from your graveyard to your hand.

(deffacts evolution-witness
   (needs-target (ability evolution-witness-2) (slot 1) (min 1) (max 1)))

(defrule evolution-witness-1-does-1
   (declare (salience -1))
   (resolving (ability evolution-witness-1) (source ?self))
   (permanent (id ?self) (counters $?had) (left FALSE))
   (test (= (counter-count +1/+1 ?had) 0))
   =>
   (assert (todo (action add-counters) (object ?self) (counters +1/+1 2))))

(defrule evolution-witness-1
   (choosing (player ?c))
   (permanent (id ?self) (card evolution-witness) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card evolution-witness) (action activate) (ability evolution-witness-1) (cost 1 G))))

(defrule evolution-witness-2-target-1-0
   (picking (id ?id) (ability evolution-witness-2) (controller ?c))
   (zone-card (id ?p) (owner ?p-owner) (types $?p-types) (zone ?p-zone))
   (test (and (eq ?p-zone graveyard) (eq ?p-owner ?c) (not (any-of (create$ Instant Sorcery) ?p-types))))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule evolution-witness-2-does-1
   (declare (salience -1))
   (resolving (ability evolution-witness-2))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action move) (object ?t1) (to hand))))

(defrule evolution-witness-2-trigger
   (happened (id ?event) (action add-counters) (object ?self) (counters $? +1/+1 ?put&:(> ?put 0) $?))
   (permanent (id ?self) (card evolution-witness) (controller ?c))
   =>
   (assert (trigger-pending (ability evolution-witness-2) (source ?self) (controller ?c) (event ?event))))

; === Evolving Wilds ===
; {T}, Sacrifice this land: Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.

(defrule evolving-wilds-1-does-1
   (declare (salience -1))
   (resolving (ability evolving-wilds-1) (controller ?c))
   =>
   (assert (todo (action search) (player ?c) (count 1) (supertypes Basic) (types Land) (to battlefield) (tapped TRUE))))

(defrule evolving-wilds-1
   (choosing (player ?c))
   (permanent (id ?self) (card evolving-wilds) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card evolving-wilds) (action activate) (ability evolving-wilds-1) (tap TRUE) (sacrifice TRUE))))

; === Exotic Orchard ===
; {T}: Add one mana of any color that a land an opponent controls could produce.

(deffacts exotic-orchard
   (copies-mana (card exotic-orchard) (whose opponents) (colorless FALSE)))

; === Explore ===
; You may play an additional land this turn.
; Draw a card.

(defrule explore-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card explore) (controller ?c) (source ?self))
   =>
   (assert (note (name extra-land) (source ?self) (player ?c) (duration turn))))

(defrule explore-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card explore) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

; === Faerie Mastermind ===
; Flash
; Flying
; Whenever an opponent draws their second card each turn, you draw a card.
; {3}{U}: Each player draws a card.

(defrule faerie-mastermind-1-does-1
   (declare (salience -1))
   (resolving (ability faerie-mastermind-1) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule faerie-mastermind-1-trigger
   (permanent (id ?self) (card faerie-mastermind) (controller ?c) (left FALSE))
   (happened (id ?event) (action draw-card) (player ?p&~?c) (nth 2))
   =>
   (assert (trigger-pending (ability faerie-mastermind-1) (source ?self) (controller ?c) (event ?event))))

(defrule faerie-mastermind-2-does-1
   (declare (salience -1))
   (resolving (ability faerie-mastermind-2))
   (player (id ?each))
   =>
   (assert (todo (action draw) (player ?each) (count 1))))

(defrule faerie-mastermind-2
   (choosing (player ?c))
   (permanent (id ?self) (card faerie-mastermind) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card faerie-mastermind) (action activate) (ability faerie-mastermind-2) (cost 3 U))))

; === Faithless Looting ===
; Draw two cards, then discard two cards.
; Flashback {2}{R} (You may cast this card from your graveyard for its flashback cost. Then exile it.)

(deffacts faithless-looting
   (graveyard-cast (card faithless-looting) (name flashback) (cost 2 R)))

(defrule faithless-looting-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card faithless-looting) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 2))))

(defrule faithless-looting-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card faithless-looting) (controller ?c))
   =>
   (assert (todo (action discard) (player ?c) (count 2))))

; === Farewell ===
; Choose one or more —
; • Exile all artifacts.
; • Exile all creatures.
; • Exile all enchantments.
; • Exile all graveyards.

(deffacts farewell
   (modes (card farewell) (min 1) (max 4))
   (mode (card farewell) (number 1) (text "Exile all artifacts"))
   (mode (card farewell) (number 2) (text "Exile all creatures"))
   (mode (card farewell) (number 3) (text "Exile all enchantments"))
   (mode (card farewell) (number 4) (text "Exile all graveyards")))

(defrule farewell-spell-mode-1
   (declare (salience -1))
   (resolving (ability spell) (card farewell) (modes $? 1 $?))
   =>
   (assert (todo (action then) (ability farewell-spell-mode-1))))

(defrule farewell-spell-does-1
   (declare (salience -1))
   (resolving (ability farewell-spell-mode-1))
   (permanent (id ?all) (types $?all-types) (left FALSE))
   (test (member$ Artifact ?all-types))
   =>
   (assert (todo (action move) (object ?all) (to exile))))

(defrule farewell-spell-mode-2
   (declare (salience -2))
   (resolving (ability spell) (card farewell) (modes $? 2 $?))
   =>
   (assert (todo (action then) (ability farewell-spell-mode-2))))

(defrule farewell-spell-does-2
   (declare (salience -1))
   (resolving (ability farewell-spell-mode-2))
   (permanent (id ?all) (types $?all-types) (left FALSE))
   (test (member$ Creature ?all-types))
   =>
   (assert (todo (action move) (object ?all) (to exile))))

(defrule farewell-spell-mode-3
   (declare (salience -3))
   (resolving (ability spell) (card farewell) (modes $? 3 $?))
   =>
   (assert (todo (action then) (ability farewell-spell-mode-3))))

(defrule farewell-spell-does-3
   (declare (salience -1))
   (resolving (ability farewell-spell-mode-3))
   (permanent (id ?all) (types $?all-types) (left FALSE))
   (test (member$ Enchantment ?all-types))
   =>
   (assert (todo (action move) (object ?all) (to exile))))

(defrule farewell-spell-mode-4
   (declare (salience -4))
   (resolving (ability spell) (card farewell) (modes $? 4 $?))
   =>
   (assert (todo (action then) (ability farewell-spell-mode-4))))

(defrule farewell-spell-does-4
   (declare (salience -1))
   (resolving (ability farewell-spell-mode-4))
   (zone-card (id ?all) (zone ?all-zone))
   (test (eq ?all-zone graveyard))
   =>
   (assert (todo (action move) (object ?all) (to exile))))

; === Farseek ===
; Search your library for a Plains, Island, Swamp, or Mountain card, put it onto the battlefield tapped, then shuffle.

(defrule farseek-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card farseek) (controller ?c))
   =>
   (assert (todo (action search) (player ?c) (count 1) (subtypes Plains Island Swamp Mountain) (to battlefield) (tapped TRUE))))

; === Feed the Swarm ===
; Destroy target creature or enchantment an opponent controls. You lose life equal to that permanent's mana value.

(deffacts feed-the-swarm
   (needs-target (card feed-the-swarm) (slot 1) (min 1) (max 1)))

(defrule feed-the-swarm-spell-target-1-0
   (picking (id ?id) (ability spell) (card feed-the-swarm) (controller ?c))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (neq ?p-controller ?c) (any-of (create$ Creature Enchantment) ?p-types)))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule feed-the-swarm-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card feed-the-swarm))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action destroy) (object ?t1))))

(defrule feed-the-swarm-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card feed-the-swarm) (controller ?c))
   (target (slot 1) (object ?t1&~nil))
   (permanent (id ?t1) (mana-value ?o1-mana-value))
   =>
   (if (> (max 0 ?o1-mana-value) 0) then (assert (todo (action lose-life) (player ?c) (amount (max 0 ?o1-mana-value))))))

; === Fleshbag Marauder ===
; When this creature enters, each player sacrifices a creature of their choice.

(defrule fleshbag-marauder-1-step-2-choices
   (picking (id ?id) (ability fleshbag-marauder-1-step-2) (controller ?c))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (member$ Creature ?p-types) (eq ?p-controller ?c)))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule fleshbag-marauder-1-does-1
   (declare (salience -1))
   (resolving (ability fleshbag-marauder-1))
   (player (id ?each))
   =>
   (assert (todo (action choose) (player ?each) (count 1) (least 1) (ability fleshbag-marauder-1-step-2)
                 (reason "Choose what to sacrifice."))))

(defrule fleshbag-marauder-1-does-2
   (declare (salience -1))
   (resolving (ability fleshbag-marauder-1-step-2))
   (chosen (object ?chosen))
   =>
   (assert (todo (action sacrifice) (object ?chosen))))

(defrule fleshbag-marauder-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card fleshbag-marauder) (controller ?c))
   =>
   (assert (trigger-pending (ability fleshbag-marauder-1) (source ?self) (controller ?c) (event ?event))))

; === Flooded Grove ===
; {T}: Add {C}.
; {G/U}, {T}: Add {G}{G}, {G}{U}, or {U}{U}.

(deffacts flooded-grove
   (taps-for (card flooded-grove) (mana C))
   (taps-for (card flooded-grove) (mana GG GU UU) (cost G/U)))

; === Fortified Village ===
; As this land enters, you may reveal a Forest or Plains card from your hand. If you don't, this land enters tapped.
; {T}: Add {G} or {W}.

(deffacts fortified-village
   (enters-tapped-unless (card fortified-village) (reveal Forest Plains))
   (taps-for (card fortified-village) (mana G W)))

; === Frantic Search ===
; Draw two cards, then discard two cards. Untap up to three lands.

(defrule frantic-search-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card frantic-search) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 2))))

(defrule frantic-search-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card frantic-search) (controller ?c))
   =>
   (assert (todo (action discard) (player ?c) (count 2))))

(defrule frantic-search-spell-step-2-choices
   (picking (id ?id) (ability frantic-search-spell-step-2))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (member$ Land ?p-types))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule frantic-search-spell-does-3
   (declare (salience -3))
   (resolving (ability spell) (card frantic-search) (controller ?c))
   =>
   (assert (todo (action choose) (player ?c) (count 3) (least 0) (ability frantic-search-spell-step-2)
                 (reason "Choose what to untap."))))

(defrule frantic-search-spell-does-4
   (declare (salience -1))
   (resolving (ability frantic-search-spell-step-2))
   (chosen (object ?chosen))
   =>
   (assert (todo (action untap) (object ?chosen))))

; === Garruk's Uprising ===
; When this enchantment enters, if you control a creature with power 4 or greater, draw a card.
; Creatures you control have trample. (Each of those creatures can deal excess combat damage to the player or planeswalker it's attacking.)
; Whenever a creature you control with power 4 or greater enters, draw a card.

(defrule garruks-uprising-1-does-1
   (declare (salience -1))
   (resolving (ability garruks-uprising-1) (controller ?c))
   (exists (permanent (id ?n) (controller ?n-controller) (power ?n-power) (types $?n-types) (left FALSE)) (test (and (eq ?n-controller ?c) (>= ?n-power 4) (member$ Creature ?n-types))))
   =>
   (assert (todo (action then) (ability garruks-uprising-1-step-2))))

(defrule garruks-uprising-1-does-2
   (declare (salience -1))
   (resolving (ability garruks-uprising-1-step-2) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule garruks-uprising-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card garruks-uprising) (controller ?c))
   (exists (permanent (id ?n) (controller ?n-controller) (power ?n-power) (types $?n-types) (left FALSE)) (test (and (eq ?n-controller ?c) (>= ?n-power 4) (member$ Creature ?n-types))))
   =>
   (assert (trigger-pending (ability garruks-uprising-1) (source ?self) (controller ?c) (event ?event))))

(defrule garruks-uprising-2
   (logical (permanent (id ?self) (prints garruks-uprising) (controller ?c) (timestamp ?t) (left FALSE)))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects controller you types Creature)
                   (operations layer 6 add-keywords trample))))

(defrule garruks-uprising-3-does-1
   (declare (salience -1))
   (resolving (ability garruks-uprising-3) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule garruks-uprising-3-trigger
   (happened (id ?event) (action enter-battlefield) (object ?e))
   (permanent (id ?self) (card garruks-uprising) (controller ?c))
   (permanent (id ?e) (controller ?e-controller) (power ?e-power) (types $?e-types))
   (test (and (>= ?e-power 4) (eq ?e-controller ?c) (member$ Creature ?e-types)))
   =>
   (assert (trigger-pending (ability garruks-uprising-3) (source ?self) (controller ?c) (event ?event))))

; === Ghostly Flicker ===
; Exile two target artifacts, creatures, and/or lands you control, then return those cards to the battlefield under your control.

(deffacts ghostly-flicker
   (needs-target (card ghostly-flicker) (slot 1) (min 2) (max 2)))

(defrule ghostly-flicker-spell-target-1-0
   (picking (id ?id) (ability spell) (card ghostly-flicker) (controller ?c))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (eq ?p-controller ?c) (any-of (create$ Artifact Creature Land) ?p-types)))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule ghostly-flicker-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card ghostly-flicker))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action move) (object ?t1) (to exile))))

(defrule ghostly-flicker-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card ghostly-flicker))
   =>
   (assert (todo (action then) (ability ghostly-flicker-spell-step-2))))

(defrule ghostly-flicker-spell-does-3
   (declare (salience -1))
   (resolving (ability ghostly-flicker-spell-step-2) (controller ?c))
   (target (slot 1) (object ?t1&~nil))
   (did (action move) (was ?t1) (to exile) (object ?back))
   =>
   (assert (todo (action move) (object ?back) (to battlefield) (controller ?c))))

; === Glacial Fortress ===
; This land enters tapped unless you control a Plains or an Island.
; {T}: Add {W} or {U}.

(deffacts glacial-fortress
   (taps-for (card glacial-fortress) (mana W U)))

(defrule glacial-fortress-1
   (entering (line ?line) (object ?self) (card glacial-fortress) (controller ?c))
   (not (exists (permanent (id ?n) (controller ?n-controller) (subtypes $?n-subtypes) (left FALSE)) (test (and (eq ?n-controller ?c) (any-of (create$ Plains Island) ?n-subtypes)))))
   =>
   (propose-tapped ?line))

; === Guttersnipe ===
; Whenever you cast an instant or sorcery spell, this creature deals 2 damage to each opponent.

(defrule guttersnipe-1-does-1
   (declare (salience -1))
   (resolving (ability guttersnipe-1) (controller ?c) (source ?self))
   (player (id ?each&~?c))
   =>
   (assert (todo (action damage) (source ?self) (player ?each) (amount 2))))

(defrule guttersnipe-1-trigger
   (permanent (id ?self) (card guttersnipe) (controller ?c) (left FALSE))
   (happened (id ?event) (action cast) (player ?c) (object ?e))
   (stack-item (id ?e) (card ?e-card) (types $?e-types))
   (test (and (neq ?e-card nil) (any-of (create$ Instant Sorcery) ?e-types)))
   =>
   (assert (trigger-pending (ability guttersnipe-1) (source ?self) (controller ?c) (event ?event))))

; === Gyre Sage ===
; Evolve (Whenever a creature you control enters, if that creature has greater power or toughness than this creature, put a +1/+1 counter on this creature.)
; {T}: Add {G} for each +1/+1 counter on this creature.

(defrule gyre-sage-1
   (choosing (player ?c))
   (permanent (id ?self) (card gyre-sage) (controller ?c) (left FALSE))
   (permanent (id ?self) (counters $?o1-counters))
   (test (> (counter-count +1/+1 ?o1-counters) 0))
   =>
   (assert (action (player ?c) (object ?self) (card gyre-sage) (action mana) (tap TRUE) (adds (mana-times G (counter-count +1/+1 ?o1-counters))))))

; === Hallowed Fountain ===
; ({T}: Add {W} or {U}.)
; As this land enters, you may pay 2 life. If you don't, it enters tapped.

(deffacts hallowed-fountain
   (enters-tapped-unless (card hallowed-fountain) (life 2)))

; === Heliod's Intervention ===
; Choose one —
; • Destroy X target artifacts and/or enchantments.
; • Target player gains twice X life.

(deffacts heliods-intervention
   (modes (card heliods-intervention) (min 1) (max 1))
   (mode (card heliods-intervention) (number 1) (text "Destroy X target artifacts and/or enchantments"))
   (needs-target (card heliods-intervention) (mode 1) (slot 1) (min X) (max X))
   (mode (card heliods-intervention) (number 2) (text "Target player gains twice X life"))
   (needs-target (card heliods-intervention) (mode 2) (slot 2) (min 1) (max 1)))

(defrule heliods-intervention-spell-mode-1
   (declare (salience -1))
   (resolving (ability spell) (card heliods-intervention) (modes $? 1 $?))
   =>
   (assert (todo (action then) (ability heliods-intervention-spell-mode-1))))

(defrule heliods-intervention-spell-target-1-0
   (picking (id ?id) (ability spell) (card heliods-intervention) (mode 1))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (any-of (create$ Artifact Enchantment) ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule heliods-intervention-spell-does-1
   (declare (salience -1))
   (resolving (ability heliods-intervention-spell-mode-1))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action destroy) (object ?t1))))

(defrule heliods-intervention-spell-mode-2
   (declare (salience -2))
   (resolving (ability spell) (card heliods-intervention) (modes $? 2 $?))
   =>
   (assert (todo (action then) (ability heliods-intervention-spell-mode-2))))

(defrule heliods-intervention-spell-target-2-player
   (picking (id ?id) (ability spell) (card heliods-intervention) (mode 2))
   (player (id ?p))
   =>
   (assert (may-pick (for ?id) (slot 2) (player ?p))))

(defrule heliods-intervention-spell-does-2
   (declare (salience -1))
   (resolving (ability heliods-intervention-spell-mode-2) (x ?x))
   (target (slot 2) (player ?t2&~nil))
   =>
   (if (> (* 2 ?x) 0) then (assert (todo (action gain-life) (player ?t2) (amount (* 2 ?x))))))

; === Heroic Intervention ===
; Permanents you control gain hexproof and indestructible until end of turn.

(defrule heroic-intervention-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card heroic-intervention) (controller ?c) (timestamp ?t))
   (permanent (id ?all) (controller ?all-controller) (left FALSE))
   (test (eq ?all-controller ?c))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?all)
                   (operations layer 6 add-keywords hexproof indestructible))))

; === Impact Tremors ===
; Whenever a creature you control enters, this enchantment deals 1 damage to each opponent.

(defrule impact-tremors-1-does-1
   (declare (salience -1))
   (resolving (ability impact-tremors-1) (controller ?c) (source ?self))
   (player (id ?each&~?c))
   =>
   (assert (todo (action damage) (source ?self) (player ?each) (amount 1))))

(defrule impact-tremors-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?e))
   (permanent (id ?self) (card impact-tremors) (controller ?c))
   (permanent (id ?e) (controller ?e-controller) (types $?e-types))
   (test (and (eq ?e-controller ?c) (member$ Creature ?e-types)))
   =>
   (assert (trigger-pending (ability impact-tremors-1) (source ?self) (controller ?c) (event ?event))))

; === Island ===
; ({T}: Add {U}.)

; === Jadzia Dax, Living Legacy ===
; At the beginning of your first main phase, put a +1/+1 counter on Jadzia Dax, then add an amount of {G} equal to the number of counters on her.
; Transfer Symbiont — {2}{G}, Discard this card: Put two +1/+1 counters on target creature.

(deffacts jadzia-dax-living-legacy
   (needs-target (ability jadzia-dax-living-legacy-2) (slot 1) (min 1) (max 1))
   (hand-ability (card jadzia-dax-living-legacy) (does jadzia-dax-living-legacy-2) (cost 2 G)))

(defrule jadzia-dax-living-legacy-1-does-1
   (declare (salience -1))
   (resolving (ability jadzia-dax-living-legacy-1) (source ?self))
   =>
   (assert (todo (action add-counters) (object ?self) (counters +1/+1 1))))

(defrule jadzia-dax-living-legacy-1-does-2
   (declare (salience -2))
   (resolving (ability jadzia-dax-living-legacy-1))
   =>
   (assert (todo (action then) (ability jadzia-dax-living-legacy-1-step-2))))

(defrule jadzia-dax-living-legacy-1-does-3
   (declare (salience -1))
   (resolving (ability jadzia-dax-living-legacy-1-step-2) (controller ?c) (source ?self))
   (permanent (id ?self) (counters $?all-counters))
   =>
   (assert (todo (action add-mana) (player ?c) (mana (mana-list G (all-counters ?all-counters))))))

(defrule jadzia-dax-living-legacy-1-trigger
   (permanent (id ?self) (card jadzia-dax-living-legacy) (controller ?c) (left FALSE))
   (happened (id ?event) (action begin-step) (step main-1) (player ?c))
   =>
   (assert (trigger-pending (ability jadzia-dax-living-legacy-1) (source ?self) (controller ?c) (event ?event))))

(defrule jadzia-dax-living-legacy-2-target-1-0
   (picking (id ?id) (ability jadzia-dax-living-legacy-2))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (member$ Creature ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule jadzia-dax-living-legacy-2-does-1
   (declare (salience -1))
   (resolving (ability jadzia-dax-living-legacy-2))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action add-counters) (object ?t1) (counters +1/+1 2))))

; === Jwari Disruption ===
; Counter target spell unless its controller pays {1}.

(deffacts jwari-disruption
   (needs-target (card jwari-disruption) (slot 1) (min 1) (max 1)))

(defrule jwari-disruption-spell-target-1-0
   (picking (id ?id) (ability spell) (card jwari-disruption))
   (stack-item (id ?p) (card ?p-card))
   (test (neq ?p-card nil))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule jwari-disruption-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card jwari-disruption))
   (target (slot 1) (object ?t1&~nil))
   (stack-item (id ?t1) (controller ?o1-controller))
   =>
   (assert (todo (action offer) (player ?o1-controller) (cost 1) (otherwise jwari-disruption-spell-step-2)
                 (reason "Pay {1}, or your spell is countered."))))

(defrule jwari-disruption-spell-does-2
   (declare (salience -1))
   (resolving (ability jwari-disruption-spell-step-2))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action counter) (object ?t1))))

; === Jwari Ruins ===
; This land enters tapped.
; {T}: Add {U}.

(deffacts jwari-ruins
   (enters-tapped (card jwari-ruins))
   (taps-for (card jwari-ruins) (mana U)))

; === King T'Challa ===
; Flash
; Whenever a player draws their second card each turn, you draw a card.
; {4}{W}{U}: Transform King T'Challa. Activate only as a sorcery.

(defrule king-tchalla-1-does-1
   (declare (salience -1))
   (resolving (ability king-tchalla-1) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule king-tchalla-1-trigger
   (permanent (id ?self) (card king-tchalla) (controller ?c) (left FALSE))
   (happened (id ?event) (action draw-card) (player ?p) (nth 2))
   =>
   (assert (trigger-pending (ability king-tchalla-1) (source ?self) (controller ?c) (event ?event))))

(defrule king-tchalla-2-does-1
   (declare (salience -1))
   (resolving (ability king-tchalla-2) (source ?self))
   (permanent (id ?self) (left FALSE))
   =>
   (assert (todo (action transform) (object ?self))))

(defrule king-tchalla-2
   (choosing (player ?c))
   (permanent (id ?self) (card king-tchalla) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card king-tchalla) (action activate) (ability king-tchalla-2) (cost 4 W U) (speed sorcery))))

; === Lightning Bolt ===
; Lightning Bolt deals 3 damage to any target.

(deffacts lightning-bolt
   (needs-target (card lightning-bolt) (slot 1) (min 1) (max 1)))

(defrule lightning-bolt-spell-target-1-0
   (picking (id ?id) (ability spell) (card lightning-bolt))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (any-of (create$ Creature Planeswalker Battle) ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule lightning-bolt-spell-target-1-player
   (picking (id ?id) (ability spell) (card lightning-bolt))
   (player (id ?p))
   =>
   (assert (may-pick (for ?id) (slot 1) (player ?p))))

(defrule lightning-bolt-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card lightning-bolt) (source ?self))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action damage) (source ?self) (object ?t1) (amount 3))))

(defrule lightning-bolt-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card lightning-bolt) (source ?self))
   (target (slot 1) (player ?t1&~nil))
   =>
   (assert (todo (action damage) (source ?self) (player ?t1) (amount 3))))

; === Llanowar Elves ===
; {T}: Add {G}.

(deffacts llanowar-elves
   (taps-for (card llanowar-elves) (mana G)))

; === Mentor of the Meek ===
; Whenever another creature you control with power 2 or less enters, you may pay {1}. If you do, draw a card.

(defrule mentor-of-the-meek-1-does-1
   (declare (salience -1))
   (resolving (ability mentor-of-the-meek-1) (controller ?c))
   =>
   (assert (todo (action offer) (player ?c) (cost 1) (ability mentor-of-the-meek-1-step-2)
                 (reason "Pay {1}?"))))

(defrule mentor-of-the-meek-1-does-2
   (declare (salience -1))
   (resolving (ability mentor-of-the-meek-1-step-2) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule mentor-of-the-meek-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?e))
   (permanent (id ?self) (card mentor-of-the-meek) (controller ?c))
   (permanent (id ?e) (controller ?e-controller) (power ?e-power) (types $?e-types))
   (test (and (<= ?e-power 2) (eq ?e-controller ?c) (neq ?e ?self) (member$ Creature ?e-types)))
   =>
   (assert (trigger-pending (ability mentor-of-the-meek-1) (source ?self) (controller ?c) (event ?event))))

; === Mystic Sanctuary ===
; ({T}: Add {U}.)
; This land enters tapped unless you control three or more other Islands.
; When this land enters untapped, you may put target instant or sorcery card from your graveyard on top of your library.

(deffacts mystic-sanctuary
   (needs-target (ability mystic-sanctuary-2) (slot 1) (min 1) (max 1)))

(defrule mystic-sanctuary-1
   (entering (line ?line) (object ?self) (card mystic-sanctuary) (controller ?c))
   (not (exists (permanent (id ?n1) (controller ?n1-controller) (subtypes $?n1-subtypes) (left FALSE)) (test (and (eq ?n1-controller ?c) (neq ?n1 ?self) (member$ Island ?n1-subtypes))) (permanent (id ?n2) (controller ?n2-controller) (subtypes $?n2-subtypes) (left FALSE)) (test (and (eq ?n2-controller ?c) (neq ?n2 ?self) (member$ Island ?n2-subtypes))) (test (< ?n1 ?n2)) (permanent (id ?n3) (controller ?n3-controller) (subtypes $?n3-subtypes) (left FALSE)) (test (and (eq ?n3-controller ?c) (neq ?n3 ?self) (member$ Island ?n3-subtypes))) (test (< ?n2 ?n3))))
   =>
   (propose-tapped ?line))

(defrule mystic-sanctuary-2-does-1
   (declare (salience -1))
   (resolving (ability mystic-sanctuary-2) (controller ?c))
   =>
   (assert (todo (action offer) (player ?c) (ability mystic-sanctuary-2-step-2)
                 (reason "Put target instant or sorcery card from your graveyard on top of your library?"))))

(defrule mystic-sanctuary-2-target-1-0
   (picking (id ?id) (ability mystic-sanctuary-2) (controller ?c))
   (zone-card (id ?p) (owner ?p-owner) (types $?p-types) (zone ?p-zone))
   (test (and (eq ?p-zone graveyard) (eq ?p-owner ?c) (any-of (create$ Instant Sorcery) ?p-types)))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule mystic-sanctuary-2-does-2
   (declare (salience -1))
   (resolving (ability mystic-sanctuary-2-step-2))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action move) (object ?t1) (to library))))

(defrule mystic-sanctuary-2-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card mystic-sanctuary) (controller ?c) (tapped FALSE))
   =>
   (assert (trigger-pending (ability mystic-sanctuary-2) (source ?self) (controller ?c) (event ?event))))

; === Negate ===
; Counter target noncreature spell.

(deffacts negate
   (needs-target (card negate) (slot 1) (min 1) (max 1)))

(defrule negate-spell-target-1-0
   (picking (id ?id) (ability spell) (card negate))
   (stack-item (id ?p) (card ?p-card) (types $?p-types))
   (test (and (neq ?p-card nil) (not (member$ Creature ?p-types))))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule negate-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card negate))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action counter) (object ?t1))))

; === Night's Whisper ===
; You draw two cards and lose 2 life.

(defrule nights-whisper-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card nights-whisper) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 2))))

(defrule nights-whisper-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card nights-whisper) (controller ?c))
   =>
   (assert (todo (action lose-life) (player ?c) (amount 2))))

; === Noble Hierarch ===
; Exalted (Whenever a creature you control attacks alone, that creature gets +1/+1 until end of turn.)
; {T}: Add {G}, {W}, or {U}.

(deffacts noble-hierarch
   (taps-for (card noble-hierarch) (mana G W U)))

; === Noxious Revival ===
; ({G/P} can be paid with either {G} or 2 life.)
; Put target card from a graveyard on top of its owner's library.

(deffacts noxious-revival
   (needs-target (card noxious-revival) (slot 1) (min 1) (max 1)))

(defrule noxious-revival-spell-target-1-0
   (picking (id ?id) (ability spell) (card noxious-revival))
   (zone-card (id ?p) (zone ?p-zone))
   (test (eq ?p-zone graveyard))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule noxious-revival-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card noxious-revival))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action move) (object ?t1) (to library))))

; === Ohran Frostfang ===
; Attacking creatures you control have deathtouch.
; Whenever a creature you control deals combat damage to a player, draw a card.

(defrule ohran-frostfang-1
   (logical (permanent (id ?self) (prints ohran-frostfang) (controller ?c) (timestamp ?t) (left FALSE))
            (permanent (id ?q) (attacking ?q-attacking) (controller ?q-controller) (types $?q-types) (left FALSE))
            (test (and (eq ?q-controller ?c) (neq ?q-attacking nil) (member$ Creature ?q-types))))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects ?q)
                   (operations layer 6 add-keywords deathtouch))))

(defrule ohran-frostfang-2-does-1
   (declare (salience -1))
   (resolving (ability ohran-frostfang-2) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule ohran-frostfang-2-trigger
   (permanent (id ?self) (card ohran-frostfang) (controller ?c))
   (happened (id ?event) (action damage) (combat TRUE) (source ?e) (player ?hit&~nil) (amount ?much))
   (permanent (id ?e) (controller ?e-controller) (types $?e-types))
   (test (and (eq ?e-controller ?c) (member$ Creature ?e-types)))
   =>
   (assert (trigger-pending (ability ohran-frostfang-2) (source ?self) (controller ?c) (event ?event))))

; === Overflowing Basin ===
; {1}, {T}: Add {G}{U}.

(deffacts overflowing-basin
   (taps-for (card overflowing-basin) (mana GU) (cost 1)))

; === Path to Exile ===
; Exile target creature. Its controller may search their library for a basic land card, put that card onto the battlefield tapped, then shuffle.

(deffacts path-to-exile
   (needs-target (card path-to-exile) (slot 1) (min 1) (max 1)))

(defrule path-to-exile-spell-target-1-0
   (picking (id ?id) (ability spell) (card path-to-exile))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (member$ Creature ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule path-to-exile-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card path-to-exile))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action move) (object ?t1) (to exile))))

(defrule path-to-exile-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card path-to-exile))
   (target (slot 1) (object ?t1&~nil))
   (permanent (id ?t1) (controller ?o1-controller))
   =>
   (assert (todo (action offer) (player ?o1-controller) (ability path-to-exile-spell-step-2)
                 (reason "Search their library for a basic land card, put that card onto the battlefield tapped, then shuffle?"))))

(defrule path-to-exile-spell-does-3
   (declare (salience -1))
   (resolving (ability path-to-exile-spell-step-2))
   (resolving (asked ?asked))
   =>
   (assert (todo (action search) (player ?asked) (count 1) (supertypes Basic) (types Land) (to battlefield) (tapped TRUE))))

; === Phyrexian Arena ===
; At the beginning of your upkeep, you draw a card and lose 1 life.

(defrule phyrexian-arena-1-does-1
   (declare (salience -1))
   (resolving (ability phyrexian-arena-1) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule phyrexian-arena-1-does-2
   (declare (salience -2))
   (resolving (ability phyrexian-arena-1) (controller ?c))
   =>
   (assert (todo (action lose-life) (player ?c) (amount 1))))

(defrule phyrexian-arena-1-trigger
   (permanent (id ?self) (card phyrexian-arena) (controller ?c) (left FALSE))
   (happened (id ?event) (action begin-step) (step upkeep) (player ?c))
   =>
   (assert (trigger-pending (ability phyrexian-arena-1) (source ?self) (controller ?c) (event ?event))))

; === Pitiless Plunderer ===
; Whenever another creature you control dies, create a Treasure token. (It's an artifact with "{T}, Sacrifice this token: Add one mana of any color.")

(defrule pitiless-plunderer-1-does-1
   (declare (salience -1))
   (resolving (ability pitiless-plunderer-1) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (name "Treasure") (types Artifact) (subtypes Treasure))))

(defrule pitiless-plunderer-1-trigger
   (happened (id ?event) (from battlefield) (to graveyard) (was ?e) (object ?gone))
   (permanent (id ?self) (card pitiless-plunderer) (controller ?c))
   (permanent (id ?e) (controller ?e-controller) (types $?e-types))
   (test (and (eq ?e-controller ?c) (neq ?e ?self) (member$ Creature ?e-types)))
   (permanent (id ?e) (types $? Creature $?))
   =>
   (assert (trigger-pending (ability pitiless-plunderer-1) (source ?self) (controller ?c) (event ?event))))

; === Plains ===
; ({T}: Add {W}.)

; === Port Town ===
; As this land enters, you may reveal a Plains or Island card from your hand. If you don't, this land enters tapped.
; {T}: Add {W} or {U}.

(deffacts port-town
   (enters-tapped-unless (card port-town) (reveal Plains Island))
   (taps-for (card port-town) (mana W U)))

; === Prairie Stream ===
; ({T}: Add {W} or {U}.)
; This land enters tapped unless you control two or more basic lands.

(defrule prairie-stream-1
   (entering (line ?line) (object ?self) (card prairie-stream) (controller ?c))
   (not (exists (permanent (id ?n1) (controller ?n1-controller) (supertypes $?n1-supertypes) (types $?n1-types) (left FALSE)) (test (and (eq ?n1-controller ?c) (member$ Basic ?n1-supertypes) (member$ Land ?n1-types))) (permanent (id ?n2) (controller ?n2-controller) (supertypes $?n2-supertypes) (types $?n2-types) (left FALSE)) (test (and (eq ?n2-controller ?c) (member$ Basic ?n2-supertypes) (member$ Land ?n2-types))) (test (< ?n1 ?n2))))
   =>
   (propose-tapped ?line))

; === Rampant Growth ===
; Search your library for a basic land card, put that card onto the battlefield tapped, then shuffle.

(defrule rampant-growth-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card rampant-growth) (controller ?c))
   =>
   (assert (todo (action search) (player ?c) (count 1) (supertypes Basic) (types Land) (to battlefield) (tapped TRUE))))

; === Razorgrass Ambush ===
; Razorgrass Ambush deals 3 damage to target attacking or blocking creature.

(deffacts razorgrass-ambush
   (needs-target (card razorgrass-ambush) (slot 1) (min 1) (max 1)))

(defrule razorgrass-ambush-spell-target-1-0
   (picking (id ?id) (ability spell) (card razorgrass-ambush))
   (permanent (id ?p) (attacking ?p-attacking) (blocking ?p-blocking) (types $?p-types) (left FALSE))
   (test (and (or (neq ?p-attacking nil) (neq ?p-blocking nil)) (member$ Creature ?p-types)))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule razorgrass-ambush-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card razorgrass-ambush) (source ?self))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action damage) (source ?self) (object ?t1) (amount 3))))

; === Razorgrass Field ===
; As this land enters, you may pay 3 life. If you don't, it enters tapped.
; {T}: Add {W}.

(deffacts razorgrass-field
   (enters-tapped-unless (card razorgrass-field) (life 3))
   (taps-for (card razorgrass-field) (mana W)))

; === Reclamation Sage ===
; When this creature enters, you may destroy target artifact or enchantment.

(deffacts reclamation-sage
   (needs-target (ability reclamation-sage-1) (slot 1) (min 1) (max 1)))

(defrule reclamation-sage-1-does-1
   (declare (salience -1))
   (resolving (ability reclamation-sage-1) (controller ?c))
   =>
   (assert (todo (action offer) (player ?c) (ability reclamation-sage-1-step-2)
                 (reason "Destroy target artifact or enchantment?"))))

(defrule reclamation-sage-1-target-1-0
   (picking (id ?id) (ability reclamation-sage-1))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (any-of (create$ Artifact Enchantment) ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule reclamation-sage-1-does-2
   (declare (salience -1))
   (resolving (ability reclamation-sage-1-step-2))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action destroy) (object ?t1))))

(defrule reclamation-sage-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card reclamation-sage) (controller ?c))
   =>
   (assert (trigger-pending (ability reclamation-sage-1) (source ?self) (controller ?c) (event ?event))))

; === Rejuvenating Springs ===
; This land enters tapped unless you have two or more opponents.
; {T}: Add {G} or {U}.

(deffacts rejuvenating-springs
   (taps-for (card rejuvenating-springs) (mana G U)))

(defrule rejuvenating-springs-1
   (entering (line ?line) (object ?self) (card rejuvenating-springs) (controller ?c))
   (not (and (player (id ?a&~?c)) (player (id ?b&~?c&~?a))))
   =>
   (propose-tapped ?line))

; === Reliquary Tower ===
; You have no maximum hand size.
; {T}: Add {C}.

(deffacts reliquary-tower
   (grants (card reliquary-tower) (what hand-size) (amount 1))
   (taps-for (card reliquary-tower) (mana C)))

; === Rhystic Study ===
; Whenever an opponent casts a spell, you may draw a card unless that player pays {1}.

(defrule rhystic-study-1-does-1
   (declare (salience -1))
   (resolving (ability rhystic-study-1) (about ?about))
   =>
   (assert (todo (action offer) (player ?about) (cost 1) (otherwise rhystic-study-1-step-2)
                 (reason "Pay {1}?"))))

(defrule rhystic-study-1-does-2
   (declare (salience -1))
   (resolving (ability rhystic-study-1-step-2) (controller ?c))
   =>
   (assert (todo (action offer) (player ?c) (ability rhystic-study-1-step-3)
                 (reason "Draw a card?"))))

(defrule rhystic-study-1-does-3
   (declare (salience -1))
   (resolving (ability rhystic-study-1-step-3) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule rhystic-study-1-trigger
   (permanent (id ?self) (card rhystic-study) (controller ?c) (left FALSE))
   (happened (id ?event) (action cast) (player ?p&~?c) (object ?e))
   (stack-item (id ?e) (card ?e-card))
   (test (neq ?e-card nil))
   =>
   (assert (trigger-pending (ability rhystic-study-1) (source ?self) (controller ?c) (event ?event) (about ?p))))

; === Riot Control ===
; You gain 1 life for each creature your opponents control. Prevent all damage that would be dealt to you this turn.

(defrule riot-control-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card riot-control) (controller ?c))
   =>
   (if (> (length$ (find-all-facts ((?f permanent)) (and (neq ?f:controller ?c) (member$ Creature ?f:types) (eq ?f:left FALSE)))) 0) then (assert (todo (action gain-life) (player ?c) (amount (length$ (find-all-facts ((?f permanent)) (and (neq ?f:controller ?c) (member$ Creature ?f:types) (eq ?f:left FALSE)))))))))

(defrule riot-control-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card riot-control) (controller ?c))
   =>
   (assert (prevention (duration turn) (to-player ?c))))

; === Rogue's Passage ===
; {T}: Add {C}.
; {4}, {T}: Target creature can't be blocked this turn.

(deffacts rogues-passage
   (taps-for (card rogues-passage) (mana C))
   (needs-target (ability rogues-passage-2) (slot 1) (min 1) (max 1)))

(defrule rogues-passage-2-target-1-0
   (picking (id ?id) (ability rogues-passage-2))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (member$ Creature ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule rogues-passage-2-does-1
   (declare (salience -1))
   (resolving (ability rogues-passage-2) (timestamp ?t))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?t1)
                   (operations layer 6 add-keywords cant-be-blocked))))

(defrule rogues-passage-2
   (choosing (player ?c))
   (permanent (id ?self) (card rogues-passage) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card rogues-passage) (action activate) (ability rogues-passage-2) (cost 4) (tap TRUE))))

; === Scute Swarm ===
; Landfall — Whenever a land you control enters, create a 1/1 green Insect creature token. If you control six or more lands, create a token that's a copy of this creature instead.

(defrule scute-swarm-1-does-1
   (declare (salience -1))
   (resolving (ability scute-swarm-1) (controller ?c))
   (test (>= (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Land ?f:types) (eq ?f:left FALSE)))) 6))
   =>
   (assert (todo (action then) (ability scute-swarm-1-step-3))))

(defrule scute-swarm-1-does-2
   (declare (salience -2))
   (resolving (ability scute-swarm-1) (controller ?c))
   (not (and (test (>= (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Land ?f:types) (eq ?f:left FALSE)))) 6))))
   =>
   (assert (todo (action then) (ability scute-swarm-1-step-2))))

(defrule scute-swarm-1-does-3
   (declare (salience -1))
   (resolving (ability scute-swarm-1-step-2) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (name "Insect") (types Creature) (subtypes Insect) (colors G) (power 1) (toughness 1))))

(defrule scute-swarm-1-does-4
   (declare (salience -1))
   (resolving (ability scute-swarm-1-step-3) (controller ?c) (source ?self))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (copy ?self))))

(defrule scute-swarm-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?e))
   (permanent (id ?self) (card scute-swarm) (controller ?c))
   (permanent (id ?e) (controller ?e-controller) (types $?e-types))
   (test (and (eq ?e-controller ?c) (member$ Land ?e-types)))
   =>
   (assert (trigger-pending (ability scute-swarm-1) (source ?self) (controller ?c) (event ?event))))

; === Seaside Citadel ===
; This land enters tapped.
; {T}: Add {G}, {W}, or {U}.

(deffacts seaside-citadel
   (enters-tapped (card seaside-citadel))
   (taps-for (card seaside-citadel) (mana G W U)))

; === Sejiri Glacier ===
; This land enters tapped.
; {T}: Add {W}.

(deffacts sejiri-glacier
   (enters-tapped (card sejiri-glacier))
   (taps-for (card sejiri-glacier) (mana W)))

; === Sejiri Shelter ===
; Target creature you control gains protection from the color of your choice until end of turn.

(deffacts sejiri-shelter
   (needs-target (card sejiri-shelter) (slot 1) (min 1) (max 1)))

(defrule sejiri-shelter-spell-target-1-0
   (picking (id ?id) (ability spell) (card sejiri-shelter) (controller ?c))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (eq ?p-controller ?c) (member$ Creature ?p-types)))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule sejiri-shelter-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card sejiri-shelter) (controller ?c))
   =>
   (assert (todo (action choose-color) (player ?c) (ability sejiri-shelter-spell-step-2))))

(defrule sejiri-shelter-spell-does-2
   (declare (salience -1))
   (resolving (ability sejiri-shelter-spell-step-2) (timestamp ?t))
   (resolving (color ?color))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?t1)
                   (operations layer 6 add-keywords (sym-cat protection-from- ?color)))))

; === Selfless Spirit ===
; Flying
; Sacrifice this creature: Creatures you control gain indestructible until end of turn.

(defrule selfless-spirit-1-does-1
   (declare (salience -1))
   (resolving (ability selfless-spirit-1) (controller ?c) (timestamp ?t))
   (permanent (id ?all) (controller ?all-controller) (types $?all-types) (left FALSE))
   (test (and (eq ?all-controller ?c) (member$ Creature ?all-types)))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?all)
                   (operations layer 6 add-keywords indestructible))))

(defrule selfless-spirit-1
   (choosing (player ?c))
   (permanent (id ?self) (card selfless-spirit) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card selfless-spirit) (action activate) (ability selfless-spirit-1) (sacrifice TRUE))))

; === Shamanic Revelation ===
; Draw a card for each creature you control.
; Ferocious — You gain 4 life for each creature you control with power 4 or greater.

(defrule shamanic-revelation-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card shamanic-revelation) (controller ?c))
   =>
   (if (> (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Creature ?f:types) (eq ?f:left FALSE)))) 0) then (assert (todo (action draw) (player ?c) (count (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Creature ?f:types) (eq ?f:left FALSE)))))))))

(defrule shamanic-revelation-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card shamanic-revelation))
   =>
   (assert (todo (action then) (ability shamanic-revelation-spell-step-2))))

(defrule shamanic-revelation-spell-does-3
   (declare (salience -1))
   (resolving (ability shamanic-revelation-spell-step-2) (controller ?c))
   =>
   (if (> (* 4 (length$ (find-all-facts ((?f permanent)) (and (>= ?f:power 4) (eq ?f:controller ?c) (member$ Creature ?f:types) (eq ?f:left FALSE))))) 0) then (assert (todo (action gain-life) (player ?c) (amount (* 4 (length$ (find-all-facts ((?f permanent)) (and (>= ?f:power 4) (eq ?f:controller ?c) (member$ Creature ?f:types) (eq ?f:left FALSE))))))))))

; === Sheltered by Ghosts ===
; Enchant creature you control
; When this Aura enters, exile target nonland permanent an opponent controls until this Aura leaves the battlefield.
; Enchanted creature gets +1/+0 and has lifelink and ward {2}.

(deffacts sheltered-by-ghosts
   (enchant (card sheltered-by-ghosts) (types Creature) (controller you))
   (needs-target (ability sheltered-by-ghosts-1) (slot 1) (min 1) (max 1))
   (attached-gets (card sheltered-by-ghosts) (operations layer 6 add-keywords lifelink ward-2 layer 7c power 1 toughness 0)))

(defrule sheltered-by-ghosts-1-target-1-0
   (picking (id ?id) (ability sheltered-by-ghosts-1) (controller ?c))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (neq ?p-controller ?c) (not (member$ Land ?p-types))))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule sheltered-by-ghosts-1-does-1
   (declare (salience -1))
   (resolving (ability sheltered-by-ghosts-1) (source ?self))
   (target (slot 1) (object ?t1&~nil))
   =>
   (exile-until-left ?self ?t1))

(defrule sheltered-by-ghosts-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card sheltered-by-ghosts) (controller ?c))
   =>
   (assert (trigger-pending (ability sheltered-by-ghosts-1) (source ?self) (controller ?c) (event ?event))))

; === Shigeki, Jukai Visionary ===
; {1}{G}, {T}, Return Shigeki to its owner's hand: Reveal the top four cards of your library. You may put a land card from among them onto the battlefield tapped. Put the rest into your graveyard.
; Channel — {X}{X}{G}{G}, Discard this card: Return X target nonlegendary cards from your graveyard to your hand.

(deffacts shigeki-jukai-visionary
   (needs-target (ability shigeki-jukai-visionary-2) (slot 1) (min X) (max X))
   (hand-ability (card shigeki-jukai-visionary) (does shigeki-jukai-visionary-2) (cost X X G G)))

(defrule shigeki-jukai-visionary-1-does-1
   (declare (salience -1))
   (resolving (ability shigeki-jukai-visionary-1) (controller ?c))
   =>
   (assert (todo (action dig) (player ?c) (count 4) (types Land) (least 0) (most 1) (to battlefield) (tapped TRUE) (rest graveyard) (reveals all))))

(defrule shigeki-jukai-visionary-1
   (choosing (player ?c))
   (permanent (id ?self) (card shigeki-jukai-visionary) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card shigeki-jukai-visionary) (action activate) (ability shigeki-jukai-visionary-1) (cost 1 G) (tap TRUE) (to-hand TRUE))))

(defrule shigeki-jukai-visionary-2-target-1-0
   (picking (id ?id) (ability shigeki-jukai-visionary-2) (controller ?c))
   (zone-card (id ?p) (owner ?p-owner) (supertypes $?p-supertypes) (zone ?p-zone))
   (test (and (eq ?p-zone graveyard) (eq ?p-owner ?c) (not (member$ Legendary ?p-supertypes))))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule shigeki-jukai-visionary-2-does-1
   (declare (salience -1))
   (resolving (ability shigeki-jukai-visionary-2))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action move) (object ?t1) (to hand))))

; === Sign in Blood ===
; Target player draws two cards and loses 2 life.

(deffacts sign-in-blood
   (needs-target (card sign-in-blood) (slot 1) (min 1) (max 1)))

(defrule sign-in-blood-spell-target-1-player
   (picking (id ?id) (ability spell) (card sign-in-blood))
   (player (id ?p))
   =>
   (assert (may-pick (for ?id) (slot 1) (player ?p))))

(defrule sign-in-blood-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card sign-in-blood))
   (target (slot 1) (player ?t1&~nil))
   =>
   (assert (todo (action draw) (player ?t1) (count 2))))

(defrule sign-in-blood-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card sign-in-blood))
   (target (slot 1) (player ?t1&~nil))
   =>
   (assert (todo (action lose-life) (player ?t1) (amount 2))))

; === Simic Growth Chamber ===
; This land enters tapped.
; When this land enters, return a land you control to its owner's hand.
; {T}: Add {G}{U}.

(deffacts simic-growth-chamber
   (enters-tapped (card simic-growth-chamber))
   (taps-for (card simic-growth-chamber) (mana GU)))

(defrule simic-growth-chamber-1-step-2-choices
   (picking (id ?id) (ability simic-growth-chamber-1-step-2) (controller ?c))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (eq ?p-controller ?c) (member$ Land ?p-types)))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule simic-growth-chamber-1-does-1
   (declare (salience -1))
   (resolving (ability simic-growth-chamber-1) (controller ?c))
   =>
   (assert (todo (action choose) (player ?c) (count 1) (least 1) (ability simic-growth-chamber-1-step-2)
                 (reason "Choose what to return to hand."))))

(defrule simic-growth-chamber-1-does-2
   (declare (salience -1))
   (resolving (ability simic-growth-chamber-1-step-2))
   (chosen (object ?chosen))
   =>
   (assert (todo (action move) (object ?chosen) (to hand))))

(defrule simic-growth-chamber-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card simic-growth-chamber) (controller ?c))
   =>
   (assert (trigger-pending (ability simic-growth-chamber-1) (source ?self) (controller ?c) (event ?event))))

; === Skullclamp ===
; Equipped creature gets +1/-1.
; Whenever equipped creature dies, draw two cards.
; Equip {1}

(deffacts skullclamp
   (attached-gets (card skullclamp) (operations layer 7c power 1 toughness -1))
   (equip (card skullclamp) (cost 1)))

(defrule skullclamp-1-does-1
   (declare (salience -1))
   (resolving (ability skullclamp-1) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 2))))

(defrule skullclamp-1-trigger
   (happened (id ?event) (from battlefield) (to graveyard) (was ?e) (object ?gone))
   (permanent (id ?self) (card skullclamp) (controller ?c) (attached-to ?e))
   =>
   (assert (trigger-pending (ability skullclamp-1) (source ?self) (controller ?c) (event ?event))))

; === Skycloud Expanse ===
; {1}, {T}: Add {W}{U}.

(deffacts skycloud-expanse
   (taps-for (card skycloud-expanse) (mana WU) (cost 1)))

; === Smothering Tithe ===
; Whenever an opponent draws a card, that player may pay {2}. If the player doesn't, you create a Treasure token. (It's an artifact with "{T}, Sacrifice this token: Add one mana of any color.")

(defrule smothering-tithe-1-does-1
   (declare (salience -1))
   (resolving (ability smothering-tithe-1) (about ?about))
   =>
   (assert (todo (action offer) (player ?about) (cost 2) (otherwise smothering-tithe-1-step-2)
                 (reason "Pay {2}?"))))

(defrule smothering-tithe-1-does-2
   (declare (salience -1))
   (resolving (ability smothering-tithe-1-step-2) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (name "Treasure") (types Artifact) (subtypes Treasure))))

(defrule smothering-tithe-1-trigger
   (permanent (id ?self) (card smothering-tithe) (controller ?c) (left FALSE))
   (happened (id ?event) (action draw-card) (player ?p&~?c))
   =>
   (assert (trigger-pending (ability smothering-tithe-1) (source ?self) (controller ?c) (event ?event) (about ?p))))

; === Sol Ring ===
; {T}: Add {C}{C}.

(deffacts sol-ring
   (taps-for (card sol-ring) (mana CC)))

; === Solemn Simulacrum ===
; When this creature enters, you may search your library for a basic land card, put that card onto the battlefield tapped, then shuffle.
; When this creature dies, you may draw a card.

(defrule solemn-simulacrum-1-does-1
   (declare (salience -1))
   (resolving (ability solemn-simulacrum-1) (controller ?c))
   =>
   (assert (todo (action offer) (player ?c) (ability solemn-simulacrum-1-step-2)
                 (reason "Search your library for a basic land card, put that card onto the battlefield tapped, then shuffle?"))))

(defrule solemn-simulacrum-1-does-2
   (declare (salience -1))
   (resolving (ability solemn-simulacrum-1-step-2) (controller ?c))
   =>
   (assert (todo (action search) (player ?c) (count 1) (supertypes Basic) (types Land) (to battlefield) (tapped TRUE))))

(defrule solemn-simulacrum-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card solemn-simulacrum) (controller ?c))
   =>
   (assert (trigger-pending (ability solemn-simulacrum-1) (source ?self) (controller ?c) (event ?event))))

(defrule solemn-simulacrum-2-does-1
   (declare (salience -1))
   (resolving (ability solemn-simulacrum-2) (controller ?c))
   =>
   (assert (todo (action offer) (player ?c) (ability solemn-simulacrum-2-step-2)
                 (reason "Draw a card?"))))

(defrule solemn-simulacrum-2-does-2
   (declare (salience -1))
   (resolving (ability solemn-simulacrum-2-step-2) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule solemn-simulacrum-2-trigger
   (happened (id ?event) (from battlefield) (to graveyard) (was ?self) (object ?gone))
   (permanent (id ?self) (card solemn-simulacrum) (controller ?c))
   =>
   (assert (trigger-pending (ability solemn-simulacrum-2) (source ?self) (controller ?c) (event ?event))))

; === Sphere Grid ===
; Whenever a creature you control deals combat damage to a player, put a +1/+1 counter on that creature.
; Unlock Ability — Creatures you control with +1/+1 counters on them have reach and trample.

(defrule sphere-grid-1-does-1
   (declare (salience -1))
   (resolving (ability sphere-grid-1) (about ?about))
   =>
   (assert (todo (action add-counters) (object ?about) (counters +1/+1 1))))

(defrule sphere-grid-1-trigger
   (permanent (id ?self) (card sphere-grid) (controller ?c))
   (happened (id ?event) (action damage) (combat TRUE) (source ?e) (player ?hit&~nil) (amount ?much))
   (permanent (id ?e) (controller ?e-controller) (types $?e-types))
   (test (and (eq ?e-controller ?c) (member$ Creature ?e-types)))
   =>
   (assert (trigger-pending (ability sphere-grid-1) (source ?self) (controller ?c) (event ?event) (about ?e))))

(defrule sphere-grid-2
   (logical (permanent (id ?self) (prints sphere-grid) (controller ?c) (timestamp ?t) (left FALSE))
            (permanent (id ?q) (controller ?q-controller) (counters $?q-counters) (types $?q-types) (left FALSE))
            (test (and (> (counter-count +1/+1 ?q-counters) 0) (eq ?q-controller ?c) (member$ Creature ?q-types))))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects ?q)
                   (operations layer 6 add-keywords reach trample))))

; === Sungrass Prairie ===
; {1}, {T}: Add {G}{W}.

(deffacts sungrass-prairie
   (taps-for (card sungrass-prairie) (mana GW) (cost 1)))

; === Sunpetal Grove ===
; This land enters tapped unless you control a Forest or a Plains.
; {T}: Add {G} or {W}.

(deffacts sunpetal-grove
   (taps-for (card sunpetal-grove) (mana G W)))

(defrule sunpetal-grove-1
   (entering (line ?line) (object ?self) (card sunpetal-grove) (controller ?c))
   (not (exists (permanent (id ?n) (controller ?n-controller) (subtypes $?n-subtypes) (left FALSE)) (test (and (eq ?n-controller ?c) (any-of (create$ Forest Plains) ?n-subtypes)))))
   =>
   (propose-tapped ?line))

; === Supreme Verdict ===
; This spell can't be countered.
; Destroy all creatures.

(deffacts supreme-verdict
   (cant-be-countered (card supreme-verdict)))

(defrule supreme-verdict-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card supreme-verdict))
   (permanent (id ?all) (types $?all-types) (left FALSE))
   (test (member$ Creature ?all-types))
   =>
   (assert (todo (action destroy) (object ?all))))

; === Swan Song ===
; Counter target enchantment, instant, or sorcery spell. Its controller creates a 2/2 blue Bird creature token with flying.

(deffacts swan-song
   (needs-target (card swan-song) (slot 1) (min 1) (max 1)))

(defrule swan-song-spell-target-1-0
   (picking (id ?id) (ability spell) (card swan-song))
   (stack-item (id ?p) (card ?p-card) (types $?p-types))
   (test (and (neq ?p-card nil) (any-of (create$ Enchantment Instant Sorcery) ?p-types)))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule swan-song-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card swan-song))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action counter) (object ?t1))))

(defrule swan-song-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card swan-song))
   (target (slot 1) (object ?t1&~nil))
   (stack-item (id ?t1) (controller ?o1-controller))
   =>
   (assert (todo (action create-token) (player ?o1-controller) (count 1) (name "Bird") (types Creature) (subtypes Bird) (colors U) (keywords flying) (power 2) (toughness 2))))

; === Swiftfoot Boots ===
; Equipped creature has hexproof and haste. (It can't be the target of spells or abilities your opponents control. It can attack and {T} no matter when it came under your control.)
; Equip {1} ({1}: Attach to target creature you control. Equip only as a sorcery.)

(deffacts swiftfoot-boots
   (attached-gets (card swiftfoot-boots) (operations layer 6 add-keywords hexproof haste))
   (equip (card swiftfoot-boots) (cost 1)))

; === Swords to Plowshares ===
; Exile target creature. Its controller gains life equal to its power.

(deffacts swords-to-plowshares
   (needs-target (card swords-to-plowshares) (slot 1) (min 1) (max 1)))

(defrule swords-to-plowshares-spell-target-1-0
   (picking (id ?id) (ability spell) (card swords-to-plowshares))
   (permanent (id ?p) (types $?p-types) (left FALSE))
   (test (member$ Creature ?p-types))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule swords-to-plowshares-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card swords-to-plowshares))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action move) (object ?t1) (to exile))))

(defrule swords-to-plowshares-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card swords-to-plowshares))
   (target (slot 1) (object ?t1&~nil))
   (permanent (id ?t1) (controller ?o1-controller))
   (target (slot 1) (object ?t1&~nil))
   (permanent (id ?t1) (power ?o2-power))
   =>
   (if (> (max 0 ?o2-power) 0) then (assert (todo (action gain-life) (player ?o1-controller) (amount (max 0 ?o2-power))))))

; === Temple of Mystery ===
; This land enters tapped.
; When this land enters, scry 1. (Look at the top card of your library. You may put that card on the bottom.)
; {T}: Add {G} or {U}.

(deffacts temple-of-mystery
   (enters-tapped (card temple-of-mystery))
   (taps-for (card temple-of-mystery) (mana G U)))

(defrule temple-of-mystery-1-does-1
   (declare (salience -1))
   (resolving (ability temple-of-mystery-1) (controller ?c))
   =>
   (assert (todo (action scry) (player ?c) (count 1))))

(defrule temple-of-mystery-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card temple-of-mystery) (controller ?c))
   =>
   (assert (trigger-pending (ability temple-of-mystery-1) (source ?self) (controller ?c) (event ?event))))

; === Temple of the False God ===
; {T}: Add {C}{C}. Activate only if you control five or more lands.

(deffacts temple-of-the-false-god
   (could-produce (card temple-of-the-false-god) (mana C)))

(defrule temple-of-the-false-god-1
   (choosing (player ?c))
   (permanent (id ?self) (card temple-of-the-false-god) (controller ?c) (left FALSE))
   (test (>= (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (member$ Land ?f:types) (eq ?f:left FALSE)))) 5))
   =>
   (assert (action (player ?c) (object ?self) (card temple-of-the-false-god) (action mana) (tap TRUE) (adds CC))))

; === The Unagi of Kyoshi Island ===
; Flash
; Ward—Waterbend {4}. (Whenever this creature becomes the target of a spell or ability an opponent controls, counter it unless that player pays {4}. They can tap their artifacts and creatures to help. Each one pays for {1}.)
; Whenever an opponent draws their second card each turn, you draw two cards.

(deffacts the-unagi-of-kyoshi-island
   (ward (keyword ward-the-unagi-of-kyoshi-island-1) (cost 4) (waterbend TRUE) (reason "Ward: waterbend {4}.")))

(defrule the-unagi-of-kyoshi-island-2
   (logical (permanent (id ?self) (prints the-unagi-of-kyoshi-island) (controller ?c) (timestamp ?t) (left FALSE)))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects ?self)
                   (operations layer 6 add-keywords ward-the-unagi-of-kyoshi-island-1))))

(defrule the-unagi-of-kyoshi-island-3-does-1
   (declare (salience -1))
   (resolving (ability the-unagi-of-kyoshi-island-3) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 2))))

(defrule the-unagi-of-kyoshi-island-3-trigger
   (permanent (id ?self) (card the-unagi-of-kyoshi-island) (controller ?c) (left FALSE))
   (happened (id ?event) (action draw-card) (player ?p&~?c) (nth 2))
   =>
   (assert (trigger-pending (ability the-unagi-of-kyoshi-island-3) (source ?self) (controller ?c) (event ?event))))

; === Tireless Tracker ===
; Landfall — Whenever a land you control enters, investigate. (Create a Clue token. It's an artifact with "{2}, Sacrifice this token: Draw a card.")
; Whenever you sacrifice a Clue, put a +1/+1 counter on this creature.

(defrule tireless-tracker-1-does-1
   (declare (salience -1))
   (resolving (ability tireless-tracker-1) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (name "Clue") (types Artifact) (subtypes Clue))))

(defrule tireless-tracker-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?e))
   (permanent (id ?self) (card tireless-tracker) (controller ?c))
   (permanent (id ?e) (controller ?e-controller) (types $?e-types))
   (test (and (eq ?e-controller ?c) (member$ Land ?e-types)))
   =>
   (assert (trigger-pending (ability tireless-tracker-1) (source ?self) (controller ?c) (event ?event))))

(defrule tireless-tracker-2-does-1
   (declare (salience -1))
   (resolving (ability tireless-tracker-2) (source ?self))
   =>
   (assert (todo (action add-counters) (object ?self) (counters +1/+1 1))))

(defrule tireless-tracker-2-trigger
   (permanent (id ?self) (card tireless-tracker) (controller ?c))
   (happened (id ?event) (action sacrifice) (object ?e))
   (permanent (id ?e) (controller ?c))
   (permanent (id ?e) (subtypes $?e-subtypes))
   (test (member$ Clue ?e-subtypes))
   =>
   (assert (trigger-pending (ability tireless-tracker-2) (source ?self) (controller ?c) (event ?event))))

; === Toski, Bearer of Secrets ===
; This spell can't be countered.
; Indestructible
; Toski attacks each combat if able.
; Whenever a creature you control deals combat damage to a player, draw a card.

(deffacts toski-bearer-of-secrets
   (cant-be-countered (card toski-bearer-of-secrets)))

(defrule toski-bearer-of-secrets-1
   (logical (permanent (id ?self) (prints toski-bearer-of-secrets) (controller ?c) (timestamp ?t) (left FALSE)))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects ?self)
                   (operations layer 6 add-keywords attacks-if-able))))

(defrule toski-bearer-of-secrets-2-does-1
   (declare (salience -1))
   (resolving (ability toski-bearer-of-secrets-2) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule toski-bearer-of-secrets-2-trigger
   (permanent (id ?self) (card toski-bearer-of-secrets) (controller ?c))
   (happened (id ?event) (action damage) (combat TRUE) (source ?e) (player ?hit&~nil) (amount ?much))
   (permanent (id ?e) (controller ?e-controller) (types $?e-types))
   (test (and (eq ?e-controller ?c) (member$ Creature ?e-types)))
   =>
   (assert (trigger-pending (ability toski-bearer-of-secrets-2) (source ?self) (controller ?c) (event ?event))))

; === Ultimate Magic: Holy ===
; Permanents you control gain indestructible until end of turn. If this spell was cast from exile, prevent all damage that would be dealt to you this turn.
; Foretell {2}{W} (During your turn, you may pay {2} and exile this card from your hand face down. Cast it on a later turn for its foretell cost.)

(deffacts ultimate-magic-holy
   (foretell (card ultimate-magic-holy) (cost 2 W)))

(defrule ultimate-magic-holy-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card ultimate-magic-holy) (controller ?c) (timestamp ?t))
   (permanent (id ?all) (controller ?all-controller) (left FALSE))
   (test (eq ?all-controller ?c))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?all)
                   (operations layer 6 add-keywords indestructible))))

(defrule ultimate-magic-holy-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card ultimate-magic-holy))
   =>
   (assert (todo (action then) (ability ultimate-magic-holy-spell-step-3))))

(defrule ultimate-magic-holy-spell-does-3
   (declare (salience -1))
   (resolving (ability ultimate-magic-holy-spell-step-3))
   (resolving (from exile))
   =>
   (assert (todo (action then) (ability ultimate-magic-holy-spell-step-2))))

(defrule ultimate-magic-holy-spell-does-4
   (declare (salience -1))
   (resolving (ability ultimate-magic-holy-spell-step-2) (controller ?c))
   =>
   (assert (prevention (duration turn) (to-player ?c))))

; === Vampiric Tutor ===
; Search your library for a card, then shuffle and put that card on top. You lose 2 life.

(defrule vampiric-tutor-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card vampiric-tutor) (controller ?c))
   =>
   (assert (todo (action search) (player ?c) (count 1)  (to library))))

(defrule vampiric-tutor-spell-does-2
   (declare (salience -2))
   (resolving (ability spell) (card vampiric-tutor) (controller ?c))
   =>
   (assert (todo (action lose-life) (player ?c) (amount 2))))

; === Vandalblast ===
; Destroy target artifact you don't control.
; Overload {4}{R} (You may cast this spell for its overload cost. If you do, change "target" in its text to "each.")

(deffacts vandalblast
   (needs-target (card vandalblast) (slot 1) (min 1) (max 1) (without overload))
   (cast-option (card vandalblast) (name overload) (cost 4 R) (instead TRUE)))

(defrule vandalblast-spell-target-1-0
   (picking (id ?id) (ability spell) (card vandalblast) (controller ?c))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (neq ?p-controller ?c) (member$ Artifact ?p-types)))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule vandalblast-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card vandalblast))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (todo (action destroy) (object ?t1))))

(defrule vandalblast-overload
   (resolving (ability spell) (card vandalblast) (paid overload))
   =>
   (assert (todo (action then) (ability vandalblast-overload))))

(defrule vandalblast-overload-does-1
   (declare (salience -1))
   (resolving (ability vandalblast-overload) (controller ?c))
   (permanent (id ?all) (controller ?all-controller) (types $?all-types) (left FALSE))
   (test (and (neq ?all-controller ?c) (member$ Artifact ?all-types)))
   =>
   (assert (todo (action destroy) (object ?all))))

; === Village Rites ===
; As an additional cost to cast this spell, sacrifice a creature.
; Draw two cards.

(deffacts village-rites
   (object-cost (ability village-rites-1-cost) (does sacrifice) (count 1))
   (cast-cost (card village-rites) (pay-with village-rites-1-cost)))

(defrule village-rites-1-cost-choices
   (picking (id ?id) (ability village-rites-1-cost) (controller ?c) (source ?self))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (member$ Creature ?p-types) (eq ?p-controller ?c)))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule village-rites-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card village-rites) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 2))))

; === Viscera Seer ===
; Sacrifice a creature: Scry 1. (Look at the top card of your library. You may put that card on the bottom.)

(deffacts viscera-seer
   (object-cost (ability viscera-seer-1-cost) (does sacrifice) (count 1)))

(defrule viscera-seer-1-cost-choices
   (picking (id ?id) (ability viscera-seer-1-cost) (controller ?c) (source ?self))
   (permanent (id ?p) (controller ?p-controller) (types $?p-types) (left FALSE))
   (test (and (member$ Creature ?p-types) (eq ?p-controller ?c)))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule viscera-seer-2-does-1
   (declare (salience -1))
   (resolving (ability viscera-seer-2) (controller ?c))
   =>
   (assert (todo (action scry) (player ?c) (count 1))))

(defrule viscera-seer-2
   (choosing (player ?c))
   (permanent (id ?self) (card viscera-seer) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card viscera-seer) (action activate) (ability viscera-seer-2) (pay-with viscera-seer-1-cost))))

; === Vito, Thorn of the Dusk Rose ===
; Whenever you gain life, target opponent loses that much life.
; {3}{B}{B}: Creatures you control gain lifelink until end of turn.

(deffacts vito-thorn-of-the-dusk-rose
   (needs-target (ability vito-thorn-of-the-dusk-rose-1) (slot 1) (min 1) (max 1)))

(defrule vito-thorn-of-the-dusk-rose-1-target-1-player
   (picking (id ?id) (ability vito-thorn-of-the-dusk-rose-1) (controller ?c))
   (player (id ?p&~?c))
   =>
   (assert (may-pick (for ?id) (slot 1) (player ?p))))

(defrule vito-thorn-of-the-dusk-rose-1-does-1
   (declare (salience -1))
   (resolving (ability vito-thorn-of-the-dusk-rose-1) (about ?about))
   (target (slot 1) (player ?t1&~nil))
   =>
   (if (> ?about 0) then (assert (todo (action lose-life) (player ?t1) (amount ?about)))))

(defrule vito-thorn-of-the-dusk-rose-1-trigger
   (permanent (id ?self) (card vito-thorn-of-the-dusk-rose) (controller ?c) (left FALSE))
   (happened (id ?event) (action gain-life) (player ?c) (amount ?much&:(> ?much 0)))
   =>
   (assert (trigger-pending (ability vito-thorn-of-the-dusk-rose-1) (source ?self) (controller ?c) (event ?event) (about ?much))))

(defrule vito-thorn-of-the-dusk-rose-2-does-1
   (declare (salience -1))
   (resolving (ability vito-thorn-of-the-dusk-rose-2) (controller ?c) (timestamp ?t))
   (permanent (id ?all) (controller ?all-controller) (types $?all-types) (left FALSE))
   (test (and (eq ?all-controller ?c) (member$ Creature ?all-types)))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?all)
                   (operations layer 6 add-keywords lifelink))))

(defrule vito-thorn-of-the-dusk-rose-2
   (choosing (player ?c))
   (permanent (id ?self) (card vito-thorn-of-the-dusk-rose) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card vito-thorn-of-the-dusk-rose) (action activate) (ability vito-thorn-of-the-dusk-rose-2) (cost 3 B B))))

; === Wave Goodbye ===
; Return each creature without a +1/+1 counter on it to its owner's hand.

(defrule wave-goodbye-spell-does-1
   (declare (salience -1))
   (resolving (ability spell) (card wave-goodbye))
   (permanent (id ?all) (counters $?all-counters) (types $?all-types) (left FALSE))
   (test (and (= (counter-count +1/+1 ?all-counters) 0) (member$ Creature ?all-types)))
   =>
   (assert (todo (action move) (object ?all) (to hand))))

; === Welcoming Vampire ===
; Flying
; Whenever one or more other creatures you control with power 2 or less enter, draw a card. This ability triggers only once each turn.

(defrule welcoming-vampire-1-does-1
   (declare (salience -1))
   (resolving (ability welcoming-vampire-1) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule welcoming-vampire-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?e))
   (permanent (id ?self) (card welcoming-vampire) (controller ?c))
   (permanent (id ?e) (controller ?e-controller) (power ?e-power) (types $?e-types))
   (test (and (<= ?e-power 2) (eq ?e-controller ?c) (neq ?e ?self) (member$ Creature ?e-types)))
   (test (not (any-factp ((?h happened) (?f permanent)) (and (eq ?h:action enter-battlefield) (< ?h:id ?event) (eq ?f:id ?h:object) (and (<= ?f:power 2) (eq ?f:controller ?c) (neq ?f:id ?self) (member$ Creature ?f:types) TRUE)))))
   (not (note (name used-this-turn) (source ?self) (data welcoming-vampire-1)))
   =>
   (assert (note (name used-this-turn) (source ?self) (data welcoming-vampire-1) (duration turn)))
   (assert (trigger-pending (ability welcoming-vampire-1) (source ?self) (controller ?c) (event ?event) (single TRUE))))

; === Witch's Clinic ===
; {T}: Add {C}.
; {2}, {T}: Target commander gains lifelink until end of turn.

(deffacts witchs-clinic
   (taps-for (card witchs-clinic) (mana C))
   (needs-target (ability witchs-clinic-2) (slot 1) (min 1) (max 1)))

(defrule witchs-clinic-2-target-1-0
   (picking (id ?id) (ability witchs-clinic-2))
   (permanent (id ?p) (commander ?p-commander) (left FALSE))
   (test (eq ?p-commander TRUE))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule witchs-clinic-2-does-1
   (declare (salience -1))
   (resolving (ability witchs-clinic-2) (timestamp ?t))
   (target (slot 1) (object ?t1&~nil))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?t1)
                   (operations layer 6 add-keywords lifelink))))

(defrule witchs-clinic-2
   (choosing (player ?c))
   (permanent (id ?self) (card witchs-clinic) (controller ?c) (left FALSE))
   =>
   (assert (action (player ?c) (object ?self) (card witchs-clinic) (action activate) (ability witchs-clinic-2) (cost 2) (tap TRUE))))

; === Yavimaya Coast ===
; {T}: Add {C}.
; {T}: Add {G} or {U}. This land deals 1 damage to you.

(deffacts yavimaya-coast
   (taps-for (card yavimaya-coast) (mana C))
   (taps-for (card yavimaya-coast) (mana G U) (ability pain)))

; === Zulaport Cutthroat ===
; Whenever this creature or another creature you control dies, each opponent loses 1 life and you gain 1 life.

(defrule zulaport-cutthroat-1-does-1
   (declare (salience -1))
   (resolving (ability zulaport-cutthroat-1) (controller ?c))
   (player (id ?each&~?c))
   =>
   (assert (todo (action lose-life) (player ?each) (amount 1))))

(defrule zulaport-cutthroat-1-does-2
   (declare (salience -2))
   (resolving (ability zulaport-cutthroat-1) (controller ?c))
   =>
   (assert (todo (action gain-life) (player ?c) (amount 1))))

(defrule zulaport-cutthroat-1-trigger
   (happened (id ?event) (from battlefield) (to graveyard) (was ?e) (object ?gone))
   (permanent (id ?self) (card zulaport-cutthroat) (controller ?c))
   (permanent (id ?e))
   (test (or (eq ?e ?self) (any-factp ((?f permanent)) (and (eq ?f:id ?e) (and (eq ?f:controller ?c) (member$ Creature ?f:types) TRUE)))))
   (permanent (id ?e) (types $? Creature $?))
   =>
   (assert (trigger-pending (ability zulaport-cutthroat-1) (source ?self) (controller ?c) (event ?event))))
