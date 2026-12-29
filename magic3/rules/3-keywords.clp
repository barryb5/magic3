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

; "Spells you control can't be countered", from (note (name spells-cant-be-countered) (data ?player))
(defrule spells-cant-be-countered
   (note (name spells-cant-be-countered) (data ?c))
   ?line <- (todo (action counter) (object ?spell))
   (stack-item (id ?spell) (card ~nil) (controller ?c))
   =>
   (retract ?line))

; Ward, as the keyword ward-2: whenever this becomes the target of a spell or ability an opponent controls, counter it
; unless that player pays {2}. Two wards with the same cost on one permanent count as one.
(deffunction ward-cost (?word)
   (if (eq (str-index "ward-" ?word) 1) then (string-to-field (sub-string 6 (str-length ?word) ?word)) else FALSE))

(defrule ward-trigger
   (happened (id ?event) (action become-target) (object ?p) (source ?item) (by ?o))
   (permanent (id ?p) (controller ?c&~?o) (keywords $? ?ward $?))
   (test (integerp (ward-cost ?ward)))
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

; --- Attacking and blocking. The engine offers what is possible, and these cross off what isn't allowed. ---

(defrule defender
   ?action <- (action (action attack) (object ?p))
   (permanent (id ?p) (keywords $? defender $?))
   =>
   (retract ?action))

(defrule flying
   ?action <- (action (action block) (object ?blocker) (attacker ?attacker))
   (permanent (id ?attacker) (keywords $? flying $?))
   (not (permanent (id ?blocker) (keywords $? flying|reach $?)))
   =>
   (retract ?action))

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
