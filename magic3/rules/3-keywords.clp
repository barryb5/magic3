; Keyword abilities, written once for every card that has them.

; "Can't be destroyed", so the line goes. It is not a replacement effect.
(defrule indestructible
   ?line <- (todo (action destroy) (object ?p))
   (permanent (id ?p) (keywords $? indestructible $?))
   =>
   (retract ?line))

; Whenever a creature you control enters, if that creature has greater power or toughness than this creature,
; put a +1/+1 counter on this creature.
(defrule evolve-trigger
   (happened (id ?event) (action enter-battlefield) (object ?new))
   (permanent (id ?p&~?new) (controller ?c) (keywords $? evolve $?) (power ?pow) (toughness ?tou) (left FALSE))
   (permanent (id ?new) (controller ?c) (types $? Creature $?) (power ?new-pow) (toughness ?new-tou))
   (test (or (> ?new-pow ?pow) (> ?new-tou ?tou)))
   =>
   (assert (trigger-pending (ability evolve) (source ?p) (controller ?c) (event ?event) (about ?new))))

(defrule evolve-resolve
   (resolving (ability evolve) (source ?p) (about ?new))
   (permanent (id ?p) (power ?pow) (toughness ?tou))
   (permanent (id ?new) (power ?new-pow) (toughness ?new-tou))
   (test (or (> ?new-pow ?pow) (> ?new-tou ?tou)))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 1))))

; "Can't be the target of spells or abilities your opponents control"
(defrule hexproof
   (picking (id ?id) (targeted TRUE) (controller ?c))
   ?pick <- (may-pick (for ?id) (object ?p))
   (permanent (id ?p) (controller ~?c) (keywords $? hexproof $?))
   =>
   (retract ?pick))

; Hexproof from a colour, as the keyword hexproof-from-U (rule 702.11d)
(defrule hexproof-from
   (picking (id ?id) (targeted TRUE) (controller ?c) (colors $? ?color $?))
   ?pick <- (may-pick (for ?id) (object ?p))
   (permanent (id ?p) (controller ~?c) (keywords $?keywords&:(member$ (sym-cat hexproof-from- ?color) ?keywords)))
   =>
   (retract ?pick))

; The same for a player, from (note (name player-hexproof-from) (data ?player U B))
(defrule player-hexproof-from
   (note (name player-hexproof-from) (data ?p $?colors))
   (picking (id ?id) (targeted TRUE) (controller ~?p) (colors $?its&:(any-of ?colors ?its)))
   ?pick <- (may-pick (for ?id) (player ?p))
   =>
   (retract ?pick))

; "Can't be the target of spells or abilities"
(defrule shroud
   (picking (id ?id) (targeted TRUE))
   ?pick <- (may-pick (for ?id) (object ?p))
   (permanent (id ?p) (keywords $? shroud $?))
   =>
   (retract ?pick))

; Protection from a colour, as the keyword protection-from-W: it can't be targeted, enchanted or equipped by anything of
; that colour, whose damage is prevented. It also stops blocking, below.
(defrule protection-from-targeting-and-attaching
   (picking (id ?id) (targeted ?targeted) (ability ?ability) (source ?source) (colors $? ?color $?))
   (test (or (eq ?targeted TRUE) (eq ?ability attach)))
   ?pick <- (may-pick (for ?id) (object ?p))
   (permanent (id ?p) (keywords $?keywords))
   (test (protected ?keywords ?color ?source))
   =>
   (retract ?pick))

(defrule protection-from-damage
   ?line <- (todo (action damage) (object ?p) (source ?source))
   (permanent (id ?p) (keywords $?keywords))
   (or (permanent (id ?source) (colors $? ?color $?))
       (stack-item (id ?source) (colors $? ?color $?))
       (todo (action damage) (source ?source) (colors $? ?color $?)))   ; stated when the source has gone
   (test (protected ?keywords ?color ?source))
   =>
   (retract ?line))

; Split second: while this spell is on the stack, players can't cast spells or activate abilities that aren't mana
; abilities.
(defrule split-second
   (stack-item (keywords $? split-second $?))
   ?action <- (action (action cast|activate))
   =>
   (retract ?action))

; "This spell can't be countered", from a cant-be-countered fact
(defrule cant-be-countered
   ?line <- (todo (action counter) (object ?spell))
   (stack-item (id ?spell) (card ?card&~nil))
   (cant-be-countered (card ?card))
   =>
   (retract ?line))

; "That spell can't be countered", from (note (name cant-be-countered) (data ?spell))
(defrule spell-cant-be-countered
   (note (name cant-be-countered) (data ?spell))
   ?line <- (todo (action counter) (object ?spell))
   =>
   (retract ?line))

; "Spells you control can't be countered", from (note (name spells-cant-be-countered) (data ?player))
(defrule spells-cant-be-countered
   (note (name spells-cant-be-countered) (data ?c))
   ?line <- (todo (action counter) (object ?spell))
   (stack-item (id ?spell) (card ~nil) (controller ?c))
   =>
   (retract ?line))

; "Spells you control can't be countered by blue or black spells", from (note (name spells-cant-be-countered-by) (data ?player U B)).
; What resolves is a spell if it has a card.
(defrule spells-cant-be-countered-by
   (note (name spells-cant-be-countered-by) (data ?c $?colors))
   (resolving (object ?by))
   (stack-item (id ?by) (card ~nil) (colors $?its&:(any-of ?colors ?its)))
   ?line <- (todo (action counter) (object ?spell))
   (stack-item (id ?spell) (card ~nil) (controller ?c))
   =>
   (retract ?line))

; The number in a shared ability's name, such as 3 in storm-3, or FALSE. A card's own abilities can start with the same
; word, as storm-kiln-artist-1 does.
(deffunction number-after (?prefix ?name)
   (if (neq (str-index ?prefix ?name) 1) then (return FALSE))
   (bind ?rest (string-to-field (sub-string (+ (str-length ?prefix) 1) (str-length ?name) ?name)))
   (if (integerp ?rest) then ?rest else FALSE))

; Ward, as the keyword ward-2: whenever this becomes the target of a spell or ability an opponent controls, counter it
; unless that player pays {2}. Two wards with the same cost on one permanent count as one. For any other cost, a ward fact
; says what the keyword stands for.
(deffunction ward-cost (?word)
   (if (eq (str-index "ward-" ?word) 1) then (string-to-field (sub-string 6 (str-length ?word) ?word)) else FALSE))

(defrule ward-trigger
   (happened (id ?event) (action become-target) (object ?p) (source ?item) (by ?o))
   (permanent (id ?p) (controller ?c&~?o) (keywords $? ?ward $?))
   (test (eq (str-index "ward-" ?ward) 1))
   =>
   (assert (trigger-pending (ability ?ward) (source ?p) (controller ?c) (event ?event) (about ?item))))

(defrule ward-resolve
   (resolving (ability ?ward) (about ?item))
   (test (integerp (ward-cost ?ward)))
   (stack-item (id ?item) (controller ?o))
   =>
   (bind ?cost (ward-cost ?ward))
   (assert (todo (action offer) (player ?o) (cost ?cost) (otherwise ward-counter)
                 (reason (str-cat "Ward: pay {" ?cost "}.")))))

(defrule ward-resolve-other-costs
   (resolving (ability ?ward) (source ?p) (about ?item))
   (ward (keyword ?ward) (cost $?cost) (pay-with $?objects) (waterbend ?waterbend) (life ?life) (or-else ?other) (reason ?reason))
   (stack-item (id ?item) (controller ?o))
   =>
   (if (eq ?life power) then
      (do-for-fact ((?f permanent)) (eq ?f:id ?p) (bind ?cost (create$ ?cost (sym-cat life- (max 0 ?f:power))))))
   (assert (todo (action offer) (player ?o) (cost ?cost) (pay-with ?objects) (waterbend ?waterbend)
                 (otherwise (if (neq ?other nil) then ?other else ward-counter)) (reason ?reason))))

(defrule ward-counter
   (resolving (ability ward-counter) (about ?item))
   =>
   (assert (todo (action counter) (object ?item))))

; Cycling: discard this card to draw a card. Each card states its cost in a hand-ability fact.
(defrule cycling
   (resolving (ability cycling) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

; Suspend, for a card in exile with time counters: its owner removes one each upkeep.
(defrule suspend-tick-trigger
   (happened (id ?event) (action begin-step) (step upkeep) (player ?o))
   (zone-card (id ?card) (zone exile) (owner ?o) (suspended TRUE) (counters $?counters))
   (test (> (counter-count time ?counters) 0))
   =>
   (assert (trigger-pending (ability suspend-tick) (source ?card) (controller ?o) (event ?event))))

(defrule suspend-tick-resolve
   (resolving (ability suspend-tick) (source ?card))
   (zone-card (id ?card) (counters $?counters))
   (test (> (counter-count time ?counters) 0))
   =>
   (assert (todo (action add-counters) (object ?card) (counters time -1))))

; When the last is removed, they may cast it without paying its mana cost. A creature gains haste.
(defrule suspend-cast-trigger
   (happened (id ?event) (action add-counters) (object ?card) (counters time ?change))
   (test (< ?change 0))
   (zone-card (id ?card) (owner ?o) (suspended TRUE) (counters $?counters))
   (test (= (counter-count time ?counters) 0))
   =>
   (assert (trigger-pending (ability suspend-cast) (source ?card) (controller ?o) (event ?event))))

(defrule suspend-cast-resolve
   (resolving (ability suspend-cast) (source ?card) (controller ?c))
   =>
   (assert (todo (action cast) (object ?card) (player ?c) (haste TRUE))))

; Rebound: the engine exiles the card if it resolves after being cast from a hand, and says so. At their next upkeep its
; controller may cast it without paying its mana cost (rule 702.88a).
(defrule rebound-later
   (happened (id ?event) (action rebound) (object ?card) (player ?c))
   =>
   (assert (note (name later) (source ?card) (player ?c) (data rebound upkeep ?c ?card) (timestamp ?event))))

(defrule rebound-resolve
   (resolving (ability rebound) (about ?card) (controller ?c))
   (zone-card (id ?card) (zone exile))
   =>
   (assert (todo (action cast) (object ?card) (player ?c))))

; Soulbond, from (note (name paired) (player ?controller) (data ?creature ?creature)) (rule 702.95).
(deffunction unpaired (?id ?player)
   (and (any-factp ((?p permanent)) (and (eq ?p:id ?id) (eq ?p:controller ?player) (eq ?p:left FALSE) (member$ Creature ?p:types)))
        (not (any-factp ((?n note)) (and (eq ?n:name paired) (member$ ?id ?n:data))))))

(deffunction could-pair (?self ?player)
   (bind ?found (create$))
   (do-for-all-facts ((?p permanent)) (and (neq ?p:id ?self) (eq ?p:controller ?player) (unpaired ?p:id ?player))
      (bind ?found (create$ ?found ?p:id)))
   ?found)

(defrule soulbond-trigger
   (happened (id ?event) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (controller ?c) (keywords $? soulbond $?))
   (test (and (unpaired ?p ?c) (> (length$ (could-pair ?p ?c)) 0)))
   =>
   (assert (trigger-pending (ability soulbond) (source ?p) (controller ?c) (event ?event))))

(defrule soulbond-other-trigger
   (happened (id ?event) (action enter-battlefield) (object ?new))
   (permanent (id ?p&~?new) (controller ?c) (keywords $? soulbond $?) (left FALSE))
   (test (and (unpaired ?p ?c) (unpaired ?new ?c)))
   =>
   (assert (trigger-pending (ability soulbond) (source ?p) (controller ?c) (event ?event) (about ?new))))

(defrule soulbond-resolve
   (resolving (ability soulbond) (source ?p) (controller ?c) (about ?new))
   (test (unpaired ?p ?c))
   =>
   (bind ?found (if (eq ?new nil) then (could-pair ?p ?c) else (if (unpaired ?new ?c) then (create$ ?new) else (create$))))
   (if (> (length$ ?found) 0) then
      (assert (todo (action choose) (player ?c) (count 1) (least 0) (objects ?found) (ability soulbond-pair)
                    (reason "Pair it with which creature?")))))

(defrule soulbond-pair
   (resolving (ability soulbond-pair) (source ?p) (controller ?c))
   (chosen (object ?other))
   =>
   (assert (note (name paired) (player ?c) (data ?p ?other))))

; Until one leaves, isn't a creature any more, or is controlled by someone else (rule 702.95e)
(defrule soulbond-ends
   ?note <- (note (name paired) (player ?c) (data $? ?p $?))
   (not (permanent (id ?p) (controller ?c) (types $? Creature $?) (left FALSE)))
   =>
   (retract ?note))

; --- Attacking and blocking. The engine offers what is possible, and these cross off what isn't allowed. ---

(defrule defender
   ?action <- (action (action attack) (object ?p))
   (permanent (id ?p) (keywords $?keywords&:(member$ defender ?keywords)&:(not (member$ attacks-despite-defender ?keywords))))
   =>
   (retract ?action))

; "Can't attack", "can't block" and "can't be blocked", given as keywords like those for being made to attack
(defrule keyword-cant-attack
   ?action <- (action (action attack) (object ?p))
   (permanent (id ?p) (keywords $? cant-attack $?))
   =>
   (retract ?action))

(defrule keyword-cant-block
   ?action <- (action (action block) (object ?p))
   (permanent (id ?p) (keywords $? cant-block $?))
   =>
   (retract ?action))

(defrule keyword-cant-be-blocked
   ?action <- (action (action block) (attacker ?p))
   (permanent (id ?p) (keywords $? cant-be-blocked $?))
   =>
   (retract ?action))

(defrule flying
   ?action <- (action (action block) (object ?blocker) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? flying $?))
   (not (permanent (id ?blocker) (keywords $? flying|reach $?)))
   =>
   (retract ?action))

; Shadow and horsemanship: only what has it can block this. What has shadow can block nothing else either (rules 702.28b and 702.31b).
(defrule shadow
   ?action <- (action (action block) (object ?blocker) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $?its))
   (permanent (id ?blocker) (keywords $?own))
   (test (neq (integerp (member$ shadow ?its)) (integerp (member$ shadow ?own))))
   =>
   (retract ?action))

(defrule horsemanship
   ?action <- (action (action block) (object ?blocker) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? horsemanship $?))
   (not (permanent (id ?blocker) (keywords $? horsemanship $?)))
   =>
   (retract ?action))

; Fear and intimidate: only artifact creatures can block this, and those that are black, or that share a color with it
; (rules 702.36b and 702.13b).
(defrule fear
   ?action <- (action (action block) (object ?blocker) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? fear $?))
   (permanent (id ?blocker) (types $?types) (colors $?colors))
   (test (not (or (member$ Artifact ?types) (member$ B ?colors))))
   =>
   (retract ?action))

(defrule intimidate
   ?action <- (action (action block) (object ?blocker) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? intimidate $?) (colors $?its))
   (permanent (id ?blocker) (types $?types) (colors $?own))
   (test (not (or (member$ Artifact ?types) (and (> (length$ ?its) 0) (any-of ?its ?own)))))
   =>
   (retract ?action))

; Skulk: creatures with greater power can't block this (rule 702.118b).
(defrule skulk
   ?action <- (action (action block) (object ?blocker) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? skulk $?) (power ?power))
   (permanent (id ?blocker) (power ?more&:(> ?more ?power)))
   =>
   (retract ?action))

; Decayed: it can't block, and is sacrificed at the end of a combat in which it attacks (rule 702.147a).
(defrule decayed-cant-block
   ?action <- (action (action block) (object ?p))
   (permanent (id ?p) (keywords $? decayed $?))
   =>
   (retract ?action))

(defrule decayed-trigger
   (happened (id ?event) (action attack) (object ?p))
   (permanent (id ?p) (controller ?c) (keywords $? decayed $?))
   =>
   (assert (trigger-pending (ability decayed) (source ?p) (controller ?c) (event ?event))))

(defrule decayed-resolve
   (resolving (ability decayed) (source ?p) (controller ?c) (timestamp ?t))
   =>
   (assert (note (name later) (source ?p) (player ?c) (data decayed-end end-combat any ?p) (timestamp ?t))))

(defrule decayed-end
   (resolving (ability decayed-end) (about ?p) (controller ?c))
   (permanent (id ?p) (controller ?c) (left FALSE))
   =>
   (assert (todo (action sacrifice) (object ?p))))

; Unleash: it may enter with a +1/+1 counter, and can't block while it has one (rule 702.98a).
(defrule unleash
   (entering (line ?line) (object ?p) (card ?card))
   (unleashes (card ?card))
   =>
   (assert (proposal (line ?line) (rule unleash) (source ?p) (riot unleash))))

(defrule unleashed-cant-block
   ?action <- (action (action block) (object ?p))
   (permanent (id ?p) (keywords $? unleash $?) (counters $?counters&:(> (counter-count +1/+1 ?counters) 0)))
   =>
   (retract ?action))

; Flanking: a creature without flanking that blocks this gets -1/-1 until end of turn (rule 702.25a).
(defrule flanking-trigger
   (happened (id ?event) (action block) (object ?blocker) (attacker ?p))
   (permanent (id ?p) (controller ?c) (keywords $? flanking $?))
   (not (permanent (id ?blocker) (keywords $? flanking $?)))
   =>
   (assert (trigger-pending (ability flanking) (source ?p) (controller ?c) (event ?event) (about ?blocker))))

(defrule flanking-resolve
   (resolving (ability flanking) (about ?blocker) (timestamp ?t))
   (permanent (id ?blocker) (left FALSE))
   =>
   (assert (effect (source nil) (timestamp ?t) (duration turn) (affects ?blocker) (operations layer 7c power -1 toughness -1))))

; Ascend: once a player with a permanent that has it controls ten permanents, they have the city's blessing for the rest of the
; game (rule 702.131b).
(defrule ascend
   (happened)
   (permanent (controller ?c) (keywords $? ascend $?) (left FALSE))
   (not (note (name citys-blessing) (data ?c)))
   (test (>= (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (eq ?f:left FALSE)))) 10))
   =>
   (assert (note (name citys-blessing) (data ?c))))

; Landwalk: can't be blocked while the defending player controls a land of this kind.
(deftemplate landwalk (slot keyword) (slot land))
(deffacts landwalks
   (landwalk (keyword plainswalk) (land Plains))
   (landwalk (keyword islandwalk) (land Island))
   (landwalk (keyword swampwalk) (land Swamp))
   (landwalk (keyword mountainwalk) (land Mountain))
   (landwalk (keyword forestwalk) (land Forest)))

(defrule landwalk
   ?action <- (action (action block) (player ?defender) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? ?keyword $?))
   (landwalk (keyword ?keyword) (land ?land))
   (exists (permanent (controller ?defender) (types $? Land $?) (subtypes $? ?land $?)))
   =>
   (retract ?action))

(defrule nonbasic-landwalk
   ?action <- (action (action block) (player ?defender) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? nonbasic-landwalk $?))
   (exists (permanent (controller ?defender) (types $? Land $?) (supertypes $?supertypes&:(not (member$ Basic ?supertypes)))))
   =>
   (retract ?action))

; Can't be blocked except by two or more creatures.
(defrule menace
   (action (action block) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? menace $?))
   =>
   (assert (limit (attacker ?attacker) (least 2))))

; --- Being made to attack or block. Cards give these as keywords, though Magic has no such words for them. ---

; "Attacks each combat if able"
(defrule attacks-if-able
   (action (action attack) (id ?option) (object ?p))
   (permanent (id ?p) (keywords $? attacks-if-able $?))
   =>
   (assert (obeys (option ?option) (object ?p) (requirement attacks-if-able))))

; "Blocks each combat if able"
(defrule blocks-if-able
   (action (action block) (id ?option) (object ?p))
   (permanent (id ?p) (keywords $? blocks-if-able $?))
   =>
   (assert (obeys (option ?option) (object ?p) (requirement blocks-if-able))))

; "Must be blocked if able". It is one requirement on the attacker, so one blocker is enough.
(defrule must-be-blocked
   (action (action block) (id ?option) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? must-be-blocked $?))
   =>
   (assert (obeys (option ?option) (object ?attacker) (requirement must-be-blocked))))

; "All creatures able to block this creature do so"
(defrule lure
   (action (action block) (id ?option) (object ?p) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? lure $?))
   =>
   (assert (obeys (option ?option) (object ?p) (requirement lure) (source ?attacker))))

; Goad: attacks each combat if able, and attacks a player other than the one who goaded it if able. (goad) is in
; 2-shared.clp.
(defrule goaded-attacks
   (note (name goaded) (data ?p ?by))
   (action (action attack) (id ?option) (object ?p))
   =>
   (assert (obeys (option ?option) (object ?p) (requirement goaded) (source ?by))))

(defrule goaded-attacks-someone-else
   (note (name goaded) (data ?p ?by))
   (action (action attack) (id ?option) (object ?p) (defender ~?by) (attacked nil))
   =>
   (assert (obeys (option ?option) (object ?p) (requirement goaded-elsewhere) (source ?by))))

(defrule protection-from-blocking
   ?action <- (action (action block) (object ?blocker) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $?keywords))
   (permanent (id ?blocker) (colors $? ?color $?))
   (test (protected ?keywords ?color ?blocker))
   =>
   (retract ?action))

; Whenever a creature you control attacks alone, that creature gets +1/+1 until end of turn.
(defrule exalted-trigger
   (happened (id ?event) (action attack) (object ?attacker) (by ?c) (amount 1))
   (permanent (id ?p) (controller ?c) (keywords $? exalted $?))
   =>
   (assert (trigger-pending (ability exalted) (source ?p) (controller ?c) (event ?event) (about ?attacker))))

(defrule exalted-resolve
   (resolving (ability exalted) (about ?attacker) (timestamp ?t))
   (permanent (id ?attacker) (left FALSE))
   =>
   (assert (effect (source nil) (timestamp ?t) (duration turn) (affects ?attacker)
                   (operations layer 7c power 1 toughness 1))))

; --- Battles ---

; When the last defense counter is removed from a Siege, exile it, then you may cast it transformed without paying
; its mana cost. If several were removed at once in parts, only the last part triggers this.
(defrule siege-trigger
   (happened (id ?event) (action add-counters) (object ?p) (counters defense ?change&:(< ?change 0)))
   (not (happened (id ?later&:(> ?later ?event)) (action add-counters) (object ?p) (counters defense ?)))
   (permanent (id ?p) (controller ?c) (subtypes $? Siege $?) (counters $?counters) (left FALSE))
   (test (= (counter-count defense ?counters) 0))
   =>
   (assert (trigger-pending (ability siege) (source ?p) (controller ?c) (event ?event))))

(defrule siege-resolve
   (resolving (ability siege) (source ?p) (controller ?c))
   (permanent (id ?p) (left FALSE))
   =>
   (assert (todo (action move) (object ?p) (to exile)))
   (assert (todo (action cast) (object ?p) (player ?c) (face 1))))

; --- Keywords that trigger ---

; Prowess: whenever you cast a noncreature spell, this gets +1/+1 until end of turn.
(defrule prowess-trigger
   (happened (id ?event) (action cast) (player ?c) (object ?spell))
   (stack-item (id ?spell) (types $?types&:(not (member$ Creature ?types))))
   (permanent (id ?p) (controller ?c) (keywords $? prowess $?) (left FALSE))
   =>
   (assert (trigger-pending (ability prowess) (source ?p) (controller ?c) (event ?event))))

(defrule prowess-resolve
   (resolving (ability prowess) (source ?p) (timestamp ?t))
   (permanent (id ?p) (left FALSE))
   =>
   (assert (effect (source nil) (timestamp ?t) (duration turn) (affects ?p) (operations layer 7c power 1 toughness 1))))

; Firebending, as the keyword firebending-2: whenever this creature attacks, add {R}{R}, which lasts until end of combat (rule
; 702.189a). With "firebending X", the keyword is the card's own, such as firebending-sun-warriors-1, and its rules work out X.
(defrule firebending-trigger
   (happened (id ?event) (action attack) (object ?p))
   (permanent (id ?p) (controller ?c) (keywords $?before ?fire $?))
   (test (eq (str-index "firebending-" ?fire) 1))
   =>
   (assert (trigger-pending (ability ?fire) (source ?p) (controller ?c) (event ?event) (which (length$ ?before)))))

(defrule firebending-resolve
   (resolving (ability ?ability) (controller ?c))
   (test (number-after "firebending-" ?ability))
   =>
   (assert (todo (action add-mana) (player ?c) (duration combat) (mana (mana-list R (number-after "firebending-" ?ability))))))

; Increment: whenever you cast a spell, if you spent more mana on it than this creature's power or toughness, put a +1/+1
; counter on this creature. It is checked again as it resolves.
(defrule increment-trigger
   (happened (id ?event) (action cast) (player ?c) (object ?spell))
   (stack-item (id ?spell) (spent ?n))
   (permanent (id ?p) (controller ?c) (keywords $? increment $?) (power ?power) (toughness ?toughness&:(> ?n (min ?power ?toughness))) (left FALSE))
   =>
   (assert (trigger-pending (ability (sym-cat increment- ?n)) (source ?p) (controller ?c) (event ?event))))

(defrule increment-resolve
   (resolving (ability ?ability) (source ?p))
   (test (number-after "increment-" ?ability))
   (permanent (id ?p) (left FALSE) (power ?power) (toughness ?toughness))
   (test (> (number-after "increment-" ?ability) (min ?power ?toughness)))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 1))))

; Storm: when you cast this, copy it for each spell cast before it this turn.
(defrule storm-trigger
   (happened (id ?event) (action cast) (player ?c) (object ?spell))
   (stack-item (id ?spell) (keywords $? storm $?))
   =>
   (bind ?before -1)
   (do-for-all-facts ((?p player)) TRUE (bind ?before (+ ?before ?p:spells)))
   (if (> ?before 0) then
      (assert (trigger-pending (ability (sym-cat storm- ?before)) (source ?spell) (controller ?c) (event ?event) (about ?spell)))))

(defrule storm-resolve
   (resolving (ability ?ability) (controller ?c) (about ?spell))
   (test (number-after "storm-" ?ability))
   =>
   (loop-for-count (number-after "storm-" ?ability) do
      (assert (todo (action copy) (object ?spell) (player ?c)))))

; Cascade: when you cast this, exile cards from the top of your library until you exile a nonland card that costs less.
; You may cast it without paying its mana cost. Put the rest on the bottom in a random order.
(defrule cascade-trigger
   (happened (id ?event) (action cast) (player ?c) (object ?spell))
   (stack-item (id ?spell) (keywords $? cascade $?) (mana-value ?n))
   =>
   (assert (trigger-pending (ability (sym-cat cascade- ?n)) (source ?spell) (controller ?c) (event ?event))))

; Each further instance triggers separately (rule 702.85c).
(defrule cascade-again
   (happened (id ?event) (action cast) (player ?c) (object ?spell))
   (stack-item (id ?spell) (card ?card) (keywords $? cascade $?) (mana-value ?n))
   (has-times (card ?card) (keyword cascade) (times ?times))
   =>
   (loop-for-count (?which 2 ?times) do
      (assert (trigger-pending (ability (sym-cat cascade- ?n)) (source ?spell) (controller ?c) (event ?event) (which ?which)))))

(defrule cascade-resolve
   (resolving (ability ?ability) (controller ?c))
   (test (number-after "cascade-" ?ability))
   =>
   (assert (todo (action dig-until) (player ?c) (without Land) (ability cast-cascaded)
                 (amount (- (number-after "cascade-" ?ability) 1)))))

(defrule cast-cascaded
   (resolving (ability cast-cascaded) (controller ?c) (x ?most))
   (chosen (object ?card))
   =>
   (assert (todo (action cast) (object ?card) (player ?c) (amount ?most))))

; Discover N does the same with cards that cost N or less, and a card that isn't cast goes to hand (rule 701.57a).
(defrule cast-discovered
   (resolving (ability cast-discovered) (controller ?c) (x ?most))
   (chosen (object ?card))
   =>
   (assert (todo (action cast) (object ?card) (player ?c) (amount ?most)))
   (assert (todo (action then) (ability take-discovered))))

(defrule take-discovered
   (resolving (ability take-discovered))
   (chosen (object ?card))
   (zone-card (id ?card) (zone exile))
   =>
   (assert (todo (action move) (object ?card) (to hand))))

; Evoke: if this was cast for its evoke cost, sacrifice it when it enters.
(defrule evoke-trigger
   (happened (id ?event) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (controller ?c) (paid evoke))
   =>
   (assert (trigger-pending (ability evoke) (source ?p) (controller ?c) (event ?event))))

(defrule evoke-resolve
   (resolving (ability evoke) (source ?p) (controller ?c))
   (permanent (id ?p) (controller ?c) (left FALSE))
   =>
   (assert (todo (action sacrifice) (object ?p))))

; Dash: if this was cast for its dash cost, it has haste, and goes to its owner's hand at the next end step.
(defrule dash-haste
   (logical (permanent (id ?p) (paid dash) (timestamp ?t)))
   =>
   (assert (effect (source ?p) (timestamp ?t) (duration source) (affects ?p) (operations layer 6 add-keywords haste))))

(defrule dash-later
   (happened (action enter-battlefield) (object ?p))
   (permanent (id ?p) (controller ?c) (paid dash) (timestamp ?t))
   =>
   (assert (note (name later) (source ?p) (player ?c) (data dash-return end any ?p) (timestamp ?t))))

(defrule dash-return
   (resolving (ability dash-return) (about ?p))
   (permanent (id ?p) (left FALSE))
   =>
   (assert (todo (action move) (object ?p) (to hand))))

; Blitz: if this was cast for its blitz cost, it has haste and "When this dies, draw a card", and is sacrificed at the next end
; step (rule 702.152a). The keyword blitzed stands for the ability in quotation marks.
(defrule blitz-haste
   (logical (permanent (id ?p) (paid blitz) (timestamp ?t)))
   =>
   (assert (effect (source ?p) (timestamp ?t) (duration source) (affects ?p) (operations layer 6 add-keywords haste blitzed))))

(defrule blitz-dies
   (happened (id ?event) (from battlefield) (to graveyard) (was ?p))
   (permanent (id ?p) (controller ?c) (keywords $? blitzed $?))
   =>
   (assert (trigger-pending (ability blitz-draw) (source ?p) (controller ?c) (event ?event))))

(defrule blitz-draw
   (resolving (ability blitz-draw) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule blitz-later
   (happened (action enter-battlefield) (object ?p))
   (permanent (id ?p) (controller ?c) (paid blitz) (timestamp ?t))
   =>
   (assert (note (name later) (source ?p) (player ?c) (data blitz-sacrifice end any ?p) (timestamp ?t))))

(defrule blitz-sacrifice
   (resolving (ability blitz-sacrifice) (controller ?c) (about ?p))
   (permanent (id ?p) (controller ?c) (left FALSE))
   =>
   (assert (todo (action sacrifice) (object ?p))))

; --- Hideaway. (note (name hidden) (source ?permanent) (data ?card)) links a permanent to the card it exiled (rule 607.2a) ---

(defrule hideaway-resolve
   (resolving (ability ?ability) (controller ?c))
   (test (number-after "hideaway-" ?ability))
   =>
   (assert (todo (action dig) (player ?c) (count (number-after "hideaway-" ?ability)) (least 1) (to exile) (rest bottom)
                 (ability hide))))

(defrule hide
   (resolving (ability hide) (source ?p))
   (chosen (object ?card))
   =>
   (assert (note (name hidden) (source ?p) (data ?card))))

; --- Vehicles and Spacecraft ---

(defrule crew-choices
   (picking (id ?id) (ability ?ability) (controller ?c))
   (test (number-after "crew-" ?ability))
   (permanent (id ?p) (controller ?c) (types $? Creature $?) (tapped FALSE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

; Teamwork: as an additional cost, you may tap creatures with this much power. As with crew, one that has just come may tap.
(defrule teamwork-choices
   (picking (id ?id) (ability ?ability) (controller ?c))
   (test (number-after "teamwork-" ?ability))
   (permanent (id ?p) (controller ?c) (types $? Creature $?) (tapped FALSE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

; Sneak: in your declare blockers step, return an unblocked attacker you control to hand and pay the sneak cost instead.
(deffacts sneak
   (object-cost (ability sneak) (does return)))

(defrule sneak-choices
   (picking (id ?id) (ability sneak) (controller ?c))
   (permanent (id ?p) (controller ?c) (attacking ~nil) (blocked FALSE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

; It becomes an artifact creature until end of turn.
(defrule crew-resolve
   (resolving (ability crew) (source ?p) (timestamp ?t))
   (permanent (id ?p) (left FALSE))
   =>
   (assert (effect (source nil) (timestamp ?t) (duration turn) (affects ?p) (operations layer 4 add-types Artifact Creature))))

; Station: tap another untapped creature you control to put charge counters equal to its power on this, as a sorcery.
(deffacts station-cost
   (object-cost (ability station-creature) (does tap)))

(defrule station-choices
   (picking (id ?id) (ability station-creature) (controller ?c) (source ?self))
   (permanent (id ?p&~?self) (controller ?c) (types $? Creature $?) (tapped FALSE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule station
   (choosing (player ?c))
   (permanent (id ?p) (card ?card) (controller ?c) (keywords $? station $?) (left FALSE))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card ?card) (ability station) (pay-with station-creature)
                   (speed sorcery))))

(defrule station-resolve
   (resolving (ability station) (source ?p) (paid-with ?creature))
   (permanent (id ?creature) (power ?power))
   =>
   (assert (todo (action add-counters) (object ?p) (counters charge (max 0 ?power)))))

; --- Earthbend, on a land that notes say was earthbent: (note (name earthbent) (data ?land) (player ?c)) ---

(deffunction earthbend (?land ?player ?timestamp)
   (assert (effect (source nil) (timestamp ?timestamp) (duration always) (affects ?land)
                   (operations layer 4 add-types Creature layer 6 add-keywords haste layer 7b power 0 toughness 0)))
   (assert (note (name earthbent) (data ?land) (player ?player))))

(defrule earthbent-trigger
   ?note <- (note (name earthbent) (data ?land) (player ?c))
   (happened (id ?event) (from battlefield) (to graveyard|exile) (was ?land) (object ?card))
   =>
   (retract ?note)
   (assert (trigger-pending (ability earthbend-return) (source ?land) (controller ?c) (event ?event) (about ?card) (single TRUE))))

(defrule earthbent-return
   (resolving (ability earthbend-return) (controller ?c) (about ?card))
   (zone-card (id ?card))
   =>
   (assert (todo (action move) (object ?card) (to battlefield) (controller ?c) (tapped TRUE))))

; --- The Jace token of "Empower Jace" ---

(deffacts jace-token
   (loyalty-ability (card jace) (does jace-surveil) (loyalty -1))
   (loyalty-ability (card jace) (does jace-draw) (loyalty -3)))

(defrule jace-surveil
   (resolving (ability jace-surveil) (controller ?c))
   =>
   (assert (todo (action surveil) (player ?c) (count 1))))

(defrule jace-draw
   (resolving (ability jace-draw) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))
