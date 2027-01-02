; Rules used by more than one card.

(deffunction counter-count (?name ?counters)
   (bind ?at (member$ ?name ?counters))
   (if ?at then (nth$ (+ ?at 1) ?counters) else 0))

; Whether one of these is among those found. Nothing wanted means that anything will do.
(deffunction any-of (?wanted ?found)
   (if (= (length$ ?wanted) 0) then (return TRUE))
   (progn$ (?one ?wanted) (if (member$ ?one ?found) then (return TRUE)))
   FALSE)

; "GGG" for (mana-times G 3)
(deffunction mana-times (?mana ?times)
   (bind ?all "")
   (loop-for-count ?times do (bind ?all (str-cat ?all ?mana)))
   (sym-cat ?all))

; G G G for (mana-list G 3), as an add-mana line wants it
(deffunction mana-list (?mana ?times)
   (bind ?all (create$))
   (loop-for-count ?times do (bind ?all (create$ ?all ?mana)))
   ?all)

; 3 W W W for (cost-times 3 1 W): a cost paid this many times
(deffunction cost-times (?times $?cost)
   (bind ?all (create$))
   (progn$ (?symbol ?cost)
      (if (integerp ?symbol) then (bind ?all (create$ ?all (* ?times ?symbol)))
       else (if (eq (str-index "life-" ?symbol) 1)
             then (bind ?all (create$ ?all (sym-cat life- (* ?times (string-to-field (sub-string 6 (str-length ?symbol) ?symbol))))))
             else (bind ?all (create$ ?all (mana-list ?symbol ?times))))))
   ?all)

; How many counters of every kind
(deffunction all-counters (?counters)
   (bind ?total 0)
   (loop-for-count (?i 1 (div (length$ ?counters) 2)) do
      (bind ?total (+ ?total (nth$ (* 2 ?i) ?counters))))
   ?total)

; The highest number in this slot of these facts, or 0
(deffunction greatest-of (?facts ?slot)
   (bind ?most 0)
   (progn$ (?fact ?facts) (bind ?most (max ?most (fact-slot-value ?fact ?slot))))
   ?most)

; The sum of a slot of these facts
(deffunction total-of (?facts ?slot)
   (bind ?total 0)
   (progn$ (?fact ?facts) (bind ?total (+ ?total (fact-slot-value ?fact ?slot))))
   ?total)

; The IDs of these facts
(deffunction ids-of (?facts)
   (bind ?found (create$))
   (progn$ (?fact ?facts) (bind ?found (create$ ?found (fact-slot-value ?fact id))))
   ?found)

; The total mana value of what this player has cast this turn besides this spell, from (note (name cast-value) (player ?player)
; (data ?spell ?value)). Cards that ask for it write those.
(deffunction values-cast (?player ?besides)
   (bind ?total 0)
   (do-for-all-facts ((?n note)) (and (eq ?n:name cast-value) (eq ?n:player ?player) (neq (nth$ 1 ?n:data) ?besides))
      (bind ?total (+ ?total (nth$ 2 ?n:data))))
   ?total)

; Every colour among permanents this player controls
(deffunction colors-of (?player)
   (bind ?found (create$))
   (progn$ (?color (create$ W U B R G))
      (if (any-factp ((?f permanent)) (and (eq ?f:controller ?player) (eq ?f:left FALSE) (member$ ?color ?f:colors)))
         then (bind ?found (create$ ?found ?color))))
   ?found)

; Every card type among these facts, such as the cards in a graveyard
(deffunction types-among (?facts)
   (bind ?found (create$))
   (progn$ (?f ?facts)
      (progn$ (?type (fact-slot-value ?f types))
         (if (not (member$ ?type ?found)) then (bind ?found (create$ ?found ?type)))))
   ?found)

(deffunction doors-of (?player)
   (bind ?found (create$))
   (do-for-all-facts ((?f permanent)) (and (eq ?f:controller ?player) (eq ?f:left FALSE) (member$ Room ?f:subtypes))
      (bind ?found (create$ ?found ?f:doors)))
   ?found)

(deffunction creatures-of (?player)
   (length$ (find-all-facts ((?f permanent))
      (and (eq ?f:controller ?player) (eq ?f:left FALSE) (member$ Creature ?f:types)))))

; One of each kind there, as proliferate adds: +1/+1 3 time 0 gives +1/+1 1
(deffunction one-of-each (?counters)
   (bind ?all (create$))
   (loop-for-count (?i 1 (div (length$ ?counters) 2)) do
      (if (> (nth$ (* 2 ?i) ?counters) 0) then (bind ?all (create$ ?all (nth$ (- (* 2 ?i) 1) ?counters) 1))))
   ?all)

; Goads a creature until this player's next turn.
(deffunction goad (?creature ?player)
   (assert (note (name goaded) (data ?creature ?player) (duration next-turn) (player ?player))))

; Who controls a source of damage, or nil if it has gone
(deffunction controller-of (?source)
   (bind ?found nil)
   (do-for-fact ((?f permanent stack-item)) (eq ?f:id ?source) (bind ?found ?f:controller))
   ?found)

; Its power, or as it last was if it has left
(deffunction power-of (?id)
   (do-for-fact ((?f permanent)) (eq ?f:id ?id) (return ?f:power))
   0)

; Whether this permanent has the name of another creature this player controls, or of a creature card in their graveyard. What has no
; name doesn't share one (rule 201.2b).
(deffunction shares-its-name (?id ?player)
   (bind ?name nil)
   (do-for-fact ((?f permanent)) (eq ?f:id ?id) (bind ?name ?f:name))
   (and (neq ?name nil) (neq ?name "")
        (or (any-factp ((?f permanent)) (and (eq ?f:name ?name) (neq ?f:id ?id) (eq ?f:controller ?player) (eq ?f:left FALSE) (member$ Creature ?f:types)))
            (any-factp ((?z zone-card)) (and (eq ?z:name ?name) (eq ?z:zone graveyard) (eq ?z:owner ?player) (member$ Creature ?z:types))))))

; The attackers that it blocks, or did as it left
(deffunction blocked-by (?id)
   (do-for-fact ((?f permanent)) (eq ?f:id ?id) (return (create$ ?f:blocks)))
   (create$))

; The least toughness among creatures this player controls, for bolster
(deffunction least-toughness (?player)
   (bind ?least 1000000)
   (do-for-all-facts ((?f permanent)) (and (eq ?f:controller ?player) (eq ?f:left FALSE) (member$ Creature ?f:types))
      (bind ?least (min ?least ?f:toughness)))
   ?least)

(deffunction is-creature (?id)
   (any-factp ((?f permanent)) (and (eq ?f:id ?id) (member$ Creature ?f:types))))

(deffunction is-planeswalker-of (?id ?player)
   (any-factp ((?f permanent)) (and (eq ?f:id ?id) (eq ?f:controller ?player) (member$ Planeswalker ?f:types))))

(deffunction propose-tapped (?line)
   (assert (proposal (line ?line) (rule enters-tapped) (changes tapped TRUE))))

; Each source of riot works separately (rule 702.136b).
(deffunction propose-riot (?line ?source)
   (assert (proposal (line ?line) (rule riot) (source ?source) (riot TRUE))))

; Whether protection from this colour works against this source. The keyword protection-from-W-except-7 is for an Aura, 7,
; whose protection doesn't remove itself.
(deffunction protected (?keywords ?color ?source)
   (bind ?word (str-cat "protection-from-" ?color))
   (if (member$ (sym-cat ?word) ?keywords) then (return TRUE))
   (progn$ (?keyword ?keywords)
      (if (and (eq (str-index (str-cat ?word "-except-") ?keyword) 1)
               (neq ?keyword (sym-cat ?word "-except-" ?source)))
         then (return TRUE)))
   FALSE)

; {T}: Add one of these.
(defrule tap-for-mana
   (choosing (player ?c))
   (permanent (id ?p) (card ?card) (controller ?c) (tapped FALSE))
   (taps-for (card ?card) (mana $?mana) (ability ?ability) (cost $?cost))
   =>
   (assert (action (action mana) (player ?c) (object ?p) (card ?card) (tap TRUE) (adds ?mana) (ability ?ability)
                   (cost ?cost))))

; "This land deals 1 damage to you", as part of its mana ability
(defrule pain
   (resolving (ability pain) (source ?p) (controller ?c))
   =>
   (assert (todo (action damage) (source ?p) (player ?c) (amount 1))))

(defrule pain-2
   (resolving (ability pain-2) (source ?p) (controller ?c))
   =>
   (assert (todo (action damage) (source ?p) (player ?c) (amount 2))))

; "Pay 1 life", as part of a mana ability
(defrule pays-1-life
   (resolving (ability pays-1-life) (controller ?c))
   =>
   (assert (todo (action lose-life) (player ?c) (amount 1))))

; This land enters tapped.
(defrule always-enters-tapped
   (entering (line ?line) (card ?card))
   (enters-tapped (card ?card))
   =>
   (propose-tapped ?line))

; "As this land enters, you may ... If you don't, it enters tapped."
(defrule enters-tapped-unless
   (entering (line ?line) (card ?card))
   (enters-tapped-unless (card ?card) (life ?life) (reveal $?types))
   =>
   (assert (proposal (line ?line) (rule enters-tapped) (changes tapped TRUE)
                     (unless-life ?life) (unless-reveal ?types))))

; "You have no maximum hand size for the rest of the game"
(defrule no-maximum-hand-size
   (choosing (player ?c))
   (note (name no-maximum-hand-size) (player ?c))
   =>
   (assert (allowance (player ?c) (what hand-size) (amount 1))))

; Extra land plays, and no maximum hand size
(defrule grants
   (choosing (player ?c))
   (permanent (id ?p) (card ?card) (doors $?doors) (controller ?c))
   (grants (card ?named&:(or (eq ?named ?card) (member$ ?named ?doors))) (what ?what) (amount ?n))
   =>
   (assert (allowance (player ?c) (what ?what) (amount ?n) (source ?p))))

; "You may play an additional land this turn"
(defrule extra-land-this-turn
   (choosing (player ?c))
   (note (name extra-land) (source ?spell) (player ?c))
   =>
   (assert (allowance (player ?c) (what lands) (amount 1) (source ?spell))))

; --- Mana that other lands could produce ---

; This permanent can copy that land. The fact goes away by itself once the player has been offered actions.
(deftemplate copies-land (slot copier) (slot land))

(defrule copies-land
   (logical (choosing (player ?c))
            (permanent (id ?p) (card ?card) (controller ?c) (tapped FALSE))
            (copies-mana (card ?card) (whose ?whose))
            (permanent (id ?land) (controller ?o) (types $? Land $?))
            (test (eq ?whose (if (eq ?o ?c) then yours else opponents))))
   =>
   (assert (copies-land (copier ?p) (land ?land))))

; Copying a land that copies its opponents' lands reaches those lands too.
; It names choosing again because two such lands can support each other's facts, which would then never go away.
(defrule copies-land-through-another
   (logical (choosing)
            (copies-land (copier ?p) (land ?middle))
            (permanent (id ?middle) (card ?card) (controller ?m))
            (copies-mana (card ?card) (whose opponents))
            (permanent (id ?land) (controller ~?m) (types $? Land $?)))
   =>
   (assert (copies-land (copier ?p) (land ?land))))

; Offers each colour in ?mana, such as GU. With a +1/+1 counter, Incubation Druid makes three.
(deffunction offer-copied (?p ?card ?c ?colorless ?mana ?times)
   (loop-for-count (?i 1 (str-length ?mana)) do
      (bind ?one (sub-string ?i ?i ?mana))
      (if (or ?colorless (neq ?one "C")) then
         (assert (action (action mana) (player ?c) (object ?p) (card ?card) (tap TRUE)
                         (adds (mana-times ?one ?times)))))))

(deffunction copied-amount (?card ?counters)
   (if (and (eq ?card incubation-druid) (> (counter-count +1/+1 ?counters) 0)) then 3 else 1))

(defrule copy-stated-mana
   (copies-land (copier ?p) (land ?land))
   (permanent (id ?p) (card ?card) (controller ?c) (counters $?counters))
   (copies-mana (card ?card) (colorless ?colorless))
   (permanent (id ?land) (card ?other))
   (taps-for (card ?other) (mana $? ?mana $?))
   =>
   (offer-copied ?p ?card ?c ?colorless ?mana (copied-amount ?card ?counters)))

(defrule copy-other-mana
   (copies-land (copier ?p) (land ?land))
   (permanent (id ?p) (card ?card) (controller ?c) (counters $?counters))
   (copies-mana (card ?card) (colorless ?colorless))
   (permanent (id ?land) (card ?other))
   (could-produce (card ?other) (mana $? ?mana $?))
   =>
   (offer-copied ?p ?card ?c ?colorless ?mana (copied-amount ?card ?counters)))

(defrule copy-chosen-color
   (copies-land (copier ?p) (land ?land))
   (permanent (id ?p) (card ?card) (controller ?c) (counters $?counters))
   (permanent (id ?land) (card ?other) (chosen-color ?mana&~nil))
   (could-produce (card ?other) (chosen TRUE))
   =>
   (offer-copied ?p ?card ?c FALSE ?mana (copied-amount ?card ?counters)))

(defrule copy-basic-land-type
   (copies-land (copier ?p) (land ?land))
   (permanent (id ?p) (card ?card) (controller ?c) (counters $?counters))
   (permanent (id ?land) (subtypes $? ?type&Plains|Island|Swamp|Mountain|Forest $?))
   =>
   (bind ?mana (nth$ (member$ ?type (create$ Plains Island Swamp Mountain Forest)) (create$ W U B R G)))
   (offer-copied ?p ?card ?c FALSE ?mana (copied-amount ?card ?counters)))

(defrule copy-commander-identity
   (copies-land (copier ?p) (land ?land))
   (permanent (id ?p) (card ?card) (controller ?c) (counters $?counters))
   (permanent (id ?land) (card ?other) (controller ?o))
   (could-produce (card ?other) (identity TRUE))
   (player (id ?o) (identity $? ?mana $?))
   =>
   (offer-copied ?p ?card ?c FALSE ?mana (copied-amount ?card ?counters)))

; --- Proliferate, as a choose line with this ability ---

(defrule proliferate-permanents
   (picking (id ?id) (ability proliferate))
   (permanent (id ?p) (counters $?counters))
   (test (> (length$ (one-of-each ?counters)) 0))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule proliferate-players
   (picking (id ?id) (ability proliferate))
   (player (id ?p) (poison ?poison) (experience ?experience) (rad ?rad&:(> (+ ?poison ?experience ?rad) 0)))
   =>
   (assert (may-pick (for ?id) (player ?p))))

(defrule proliferate-counters
   (resolving (ability proliferate))
   (chosen (object ?p&~nil))
   (permanent (id ?p) (counters $?counters))
   =>
   (assert (todo (action add-counters) (object ?p) (counters (one-of-each ?counters)))))

(defrule proliferate-poison
   (resolving (ability proliferate))
   (chosen (player ?p&~nil))
   (player (id ?p) (poison ?n&:(> ?n 0)))
   =>
   (assert (todo (action add-poison) (player ?p) (amount 1))))

(defrule proliferate-experience
   (resolving (ability proliferate))
   (chosen (player ?p&~nil))
   (player (id ?p) (experience ?n&:(> ?n 0)))
   =>
   (assert (todo (action add-experience) (player ?p) (amount 1))))

(defrule proliferate-rad
   (resolving (ability proliferate))
   (chosen (player ?p&~nil))
   (player (id ?p) (rad ?n&:(> ?n 0)))
   =>
   (assert (todo (action add-rad) (player ?p) (amount 1))))

; --- Rad counters. Their ability has no source and belongs to the active player (rule 729.1) ---

; At the beginning of your precombat main phase, mill that many cards. For each nonland card milled this way, lose 1 life and
; remove one rad counter.
(defrule rad
   (happened (id ?event) (action begin-step) (step main-1) (player ?c))
   (player (id ?c) (rad ?n&:(> ?n 0)))
   =>
   (assert (trigger-pending (ability rad) (controller ?c) (event ?event))))

(defrule rad-mill
   (resolving (ability rad) (controller ?c))
   (player (id ?c) (rad ?n&:(> ?n 0)))
   =>
   (assert (todo (action mill) (player ?c) (count ?n)))
   (assert (todo (action then) (ability rad-lose))))

(defrule rad-lose
   (resolving (ability rad-lose) (controller ?c))
   =>
   (bind ?n (length$ (find-all-facts ((?z zone-card)) (and (not (member$ Land ?z:types))
      (any-factp ((?d did)) (and (eq ?d:action move) (eq ?d:from library) (eq ?d:object ?z:id)))))))
   (if (> ?n 0) then
      (assert (todo (action lose-life) (player ?c) (amount ?n)))
      (assert (todo (action add-rad) (player ?c) (amount (- 0 ?n))))))

; --- Spells cast with the cast-option flash ---

(defrule flash-sacrifice-trigger
   (happened (id ?event) (action begin-step) (step cleanup))
   (permanent (id ?p) (paid flash) (cast-from ~nil) (controller ?c) (left FALSE))
   =>
   (assert (trigger-pending (ability flash-sacrifice) (source ?p) (controller ?c) (event ?event) (single TRUE))))

(defrule flash-sacrifice
   (resolving (ability flash-sacrifice) (source ?p))
   =>
   (assert (todo (action sacrifice) (object ?p))))

; --- Artifact tokens with an ability of their own ---

(defrule treasure
   (choosing (player ?c))
   (permanent (id ?p) (card treasure) (controller ?c) (tapped FALSE))
   =>
   (assert (action (action mana) (player ?c) (object ?p) (card treasure) (tap TRUE) (sacrifice TRUE) (adds W U B R G))))

(defrule clue
   (choosing (player ?c))
   (permanent (id ?p) (card clue) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card clue) (ability clue) (cost 2) (sacrifice TRUE))))

(defrule clue-resolve
   (resolving (ability clue) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule food
   (choosing (player ?c))
   (permanent (id ?p) (card food) (controller ?c) (tapped FALSE))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card food) (ability food) (cost 2) (tap TRUE) (sacrifice TRUE))))

(defrule food-resolve
   (resolving (ability food) (controller ?c))
   =>
   (assert (todo (action gain-life) (player ?c) (amount 3))))

(defrule blood
   (choosing (player ?c))
   (permanent (id ?p) (card blood) (controller ?c) (tapped FALSE))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card blood) (ability blood) (cost 1) (tap TRUE) (sacrifice TRUE)
                   (pay-with blood-price))))

(deffacts blood-price
   (object-cost (ability blood-price) (does discard) (from hand)))

(defrule blood-resolve
   (resolving (ability blood) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule map
   (choosing (player ?c))
   (permanent (id ?p) (card map) (controller ?c) (tapped FALSE))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card map) (ability map) (cost 1) (tap TRUE) (sacrifice TRUE)
                   (speed sorcery))))

(deffacts map-target
   (needs-target (ability map) (slot 1) (min 1) (max 1)))

(defrule map-choices
   (picking (id ?id) (ability map) (controller ?c))
   (permanent (id ?p) (controller ?c) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule map-resolve
   (resolving (ability map))
   (target (slot 1) (object ?p&~nil))
   =>
   (assert (todo (action explore) (object ?p))))

(defrule mutagen
   (choosing (player ?c))
   (permanent (id ?p) (card mutagen) (controller ?c) (tapped FALSE))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card mutagen) (ability mutagen) (cost 1) (tap TRUE) (sacrifice TRUE)
                   (speed sorcery))))

(deffacts mutagen-target
   (needs-target (ability mutagen) (slot 1) (min 1) (max 1)))

(defrule mutagen-choices
   (picking (id ?id) (ability mutagen))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (slot 1) (object ?p))))

(defrule mutagen-resolve
   (resolving (ability mutagen))
   (target (slot 1) (object ?p&~nil))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 1))))

; "You may cast spells this turn as though they had flash": (note (name may-flash) (data ?player) (duration turn))
(defrule may-flash
   (choosing (player ?c))
   (note (name may-flash) (data ?c))
   =>
   (assert (allowance (player ?c) (what flash) (amount 1))))

; --- Restrictions for the turn ---

; (note (name cant-attack) (duration turn)), for every creature
(defrule cant-attack
   (note (name cant-attack))
   ?action <- (action (action attack))
   =>
   (retract ?action))

; (note (name cant-cast) (data ?player) (duration turn))
(defrule cant-cast
   (note (name cant-cast) (data ?p))
   ?action <- (action (action cast) (player ?p))
   =>
   (retract ?action))

; --- Damage prevention and life totals ---

(deffunction covers (?wanted ?found)
   (or (eq ?wanted nil) (eq ?wanted ?found)))

; An effect that prevents a set amount goes first here, though the affected player should choose the order.
(defrule prevent-next
   (declare (salience 5))
   ?prevention <- (prevention (to-player ?player) (to-object ?object) (from ?from) (combat ?combat) (amount ?left&~nil))
   ?line <- (todo (action damage) (player ?p) (object ?o) (source ?s) (combat ?c) (amount ?n))
   (test (and (covers ?player ?p) (covers ?object ?o) (covers ?from ?s) (or (neq ?combat TRUE) (eq ?c TRUE))))
   =>
   (if (> ?n ?left)
      then (modify ?line (amount (- ?n ?left)))
      else (retract ?line))
   (if (> ?left ?n)
      then (modify ?prevention (amount (- ?left ?n)))
      else (retract ?prevention)))

(defrule prevent-all
   (prevention (to-player ?player) (to-object ?object) (from ?from) (combat ?combat) (amount nil))
   ?line <- (todo (action damage) (player ?p) (object ?o) (source ?s) (combat ?c))
   (test (and (covers ?player ?p) (covers ?object ?o) (covers ?from ?s) (or (neq ?combat TRUE) (eq ?c TRUE))))
   =>
   (retract ?line))

; (note (name life-cant-change) (data ?player)). The engine also reads this, to refuse paying life.
(defrule life-cant-change
   (note (name life-cant-change) (data ?p))
   ?line <- (todo (action gain-life|lose-life) (player ?p))
   =>
   (retract ?line))

; (note (name player-hexproof) (data ?player))
(defrule player-hexproof
   (note (name player-hexproof) (data ?p))
   (picking (id ?id) (targeted TRUE) (controller ~?p))
   ?pick <- (may-pick (for ?id) (player ?p))
   =>
   (retract ?pick))

; (note (name player-protected) (data ?player)): protection from everything, even from what they control. They can't be
; targeted or enchanted, and all damage to them is prevented (rule 702.16j).
(defrule player-protected
   (note (name player-protected) (data ?p))
   (picking (id ?id) (targeted ?targeted) (ability ?ability))
   (test (or (eq ?targeted TRUE) (eq ?ability attach)))
   ?pick <- (may-pick (for ?id) (player ?p))
   =>
   (retract ?pick))

(defrule player-protected-from-damage
   (note (name player-protected) (data ?p))
   ?line <- (todo (action damage) (player ?p))
   =>
   (retract ?line))

; (note (name stays-tapped) (data ?permanent)): it doesn't untap during its controller's next untap step. The upkeep that
; follows ends this, whether or not it was tapped. With a player, it is that player's untap step.
(defrule stays-tapped
   (note (name stays-tapped) (data ?p) (player ?who))
   (turn (step untap) (active ?c&:(or (eq ?who nil) (eq ?who ?c))))
   (permanent (id ?p) (controller ?c))
   ?line <- (todo (action untap) (object ?p))
   =>
   (retract ?line))

(defrule stays-tapped-ends
   (happened (action begin-step) (step upkeep) (player ?c))
   ?note <- (note (name stays-tapped) (data ?p) (player ?who))
   (permanent (id ?p) (controller ?owner&:(eq ?c (if (eq ?who nil) then ?owner else ?who))))
   =>
   (retract ?note))

; --- Things to sacrifice as a cost ---

(deffacts shared-costs
   (object-cost (ability any-land) (does sacrifice)))

(defrule any-land
   (picking (id ?id) (ability any-land) (controller ?c))
   (permanent (id ?p) (controller ?c) (types $? Land $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

; --- What this effect has done so far ---

; How many times, such as (times-done destroy)
(deffunction times-done (?action)
   (length$ (find-all-facts ((?f did)) (eq ?f:action ?action))))

; The cards it has exiled that aren't of this type, such as (exiled-this-way Land)
(deffunction exiled-this-way (?not)
   (bind ?found (create$))
   (do-for-all-facts ((?d did) (?f zone-card))
      (and (eq ?d:action move) (eq ?d:to exile) (eq ?d:object ?f:id) (not (member$ ?not ?f:types)))
      (bind ?found (create$ ?found ?f:id)))
   ?found)

; The cards this permanent exiled that are still there, from (note (name exiled-with) (source ?permanent) (data ?card)) (rule 607.2a)
(deffunction exiled-with (?self)
   (bind ?found (create$))
   (do-for-all-facts ((?n note) (?f zone-card))
      (and (eq ?n:name exiled-with) (eq ?n:source ?self) (eq ?f:id (nth$ 1 ?n:data)) (eq ?f:zone exile))
      (bind ?found (create$ ?found ?f:id)))
   ?found)

; The objects that the line before this step chose or found
(deffunction all-chosen ()
   (bind ?found (create$))
   (do-for-all-facts ((?f chosen)) (neq ?f:object nil) (bind ?found (create$ ?found ?f:object)))
   ?found)

; The cards it has milled that are still in a graveyard
(deffunction cards-milled ()
   (find-all-facts ((?f zone-card)) (any-factp ((?d did))
      (and (eq ?d:action move) (eq ?d:from library) (eq ?d:to graveyard) (eq ?d:object ?f:id)))))

; The total amount, such as (done-this-way lose-life)
(deffunction done-this-way (?action)
   (total-of (find-all-facts ((?f did)) (eq ?f:action ?action)) amount))

; --- What has happened this turn ---
; (note (name this-turn) (data gained-life ?player) (duration turn)), for "if you gained life this turn"

(deffunction this-turn (?what ?player)
   (assert (note (name this-turn) (data ?what ?player) (duration turn))))

(defrule this-turn-players
   (happened (action ?action&gain-life|lose-life|scry|surveil|cast) (player ?p&~nil))
   =>
   (this-turn ?action ?p))

(defrule this-turn-attack
   (happened (action attack) (by ?p))
   =>
   (this-turn attack ?p))

; (note (name added-mana) (source ?permanent) (data ?ability) (duration turn)), for an add-mana line that names the ability it is from
(defrule this-turn-added-mana
   (happened (action add-mana) (source ?p) (ability ?ability&~nil))
   =>
   (assert (note (name added-mana) (source ?p) (data ?ability) (duration turn))))

; (note (name attacked) (data ?attacker ?event ?player ?defender) (duration turn)), one for each time that a creature was declared as an
; attacker. player is nil if it attacked a planeswalker or battle, and defender is the player who then was defending.
(defrule this-turn-attacked
   (happened (id ?event) (action attack) (object ?e) (player ?p) (defender ?defender))
   =>
   (assert (note (name attacked) (data ?e ?event ?p ?defender) (duration turn))))

; Who this creature is attacking, or last attacked (rule 508.5a)
(deffunction defending-player (?attacker)
   (do-for-fact ((?f permanent)) (and (eq ?f:id ?attacker) (neq ?f:attacking nil))
      (return ?f:attacking))
   (bind ?who nil)
   (bind ?last -1)
   (do-for-all-facts ((?n note)) (and (eq ?n:name attacked) (eq (nth$ 1 ?n:data) ?attacker) (> (nth$ 2 ?n:data) ?last))
      (bind ?last (nth$ 2 ?n:data))
      (bind ?who (nth$ 4 ?n:data)))
   ?who)

; An exerted creature doesn't untap in the next untap step of the player who exerted it (rule 701.39a).
(defrule this-turn-exerted
   (happened (action exert) (object ?e) (player ?p))
   =>
   (assert (note (name stays-tapped) (data ?e) (player ?p)))
   (this-turn exerted ?e))

(defrule this-turn-draw
   (happened (action draw-card) (player ?p) (nth ?n&:(>= ?n 2)))
   =>
   (this-turn draw-2 ?p))

(defrule this-turn-entered
   (happened (action enter-battlefield) (object ?e))
   (permanent (id ?e) (controller ?p) (types $? ?type $?))
   =>
   (this-turn (sym-cat entered- ?type) ?p))

(defrule this-turn-new
   (happened (action enter-battlefield) (object ?e))
   =>
   (this-turn new ?e))

(defrule this-turn-left
   (happened (from battlefield) (was ?e))
   (permanent (id ?e) (controller ?p))
   =>
   (this-turn left ?p))

(defrule this-turn-died
   (happened (from battlefield) (to graveyard) (was ?e))
   (permanent (id ?e) (controller ?p) (types $? Creature $?))
   =>
   (this-turn died ?p))

(defrule this-turn-sacrificed
   (happened (action sacrifice) (object ?e))
   (permanent (id ?e) (controller ?p))
   =>
   (this-turn sacrificed ?p))

(defrule this-turn-damage
   (happened (action damage) (player ?p&~nil))
   =>
   (this-turn damage ?p))

(defrule this-turn-attacked-with
   (happened (action attack) (object ?e))
   =>
   (this-turn attacked ?e))

(defrule this-turn-combat-damage
   (happened (action damage) (combat TRUE) (player ?p&~nil))
   =>
   (this-turn combat-damage ?p))

(defrule this-turn-combat-damage-by-assassin-or-commander
   (happened (action damage) (combat TRUE) (player ?p&~nil) (source ?s))
   (permanent (id ?s) (controller ?c) (subtypes $?subtypes) (commander ?commander))
   (test (or (eq ?commander TRUE) (member$ Assassin ?subtypes)))
   =>
   (this-turn freerunning ?c))

(defrule this-turn-attacked-player
   (happened (action attack) (by ?by) (player ?p&~nil))
   =>
   (assert (note (name attacked-player) (data ?by ?p) (duration turn))))

; (note (name life-lost) (data ?player ?event ?amount) (duration turn)), once for each time. These come first, so that a trigger can
; tell whether something had already happened by the event it is about.
(defrule this-turn-life-lost
   (declare (salience 100))
   (happened (id ?event) (action lose-life) (player ?p&~nil) (amount ?amount))
   =>
   (assert (note (name life-lost) (data ?p ?event ?amount) (duration turn))))

; How much life this player has lost this turn
(deffunction life-lost (?player)
   (bind ?total 0)
   (do-for-all-facts ((?n note)) (and (eq ?n:name life-lost) (eq (nth$ 1 ?n:data) ?player))
      (bind ?total (+ ?total (nth$ 3 ?n:data))))
   ?total)

; (note (name drew-in-step) (data ?player ?nth ?event) (duration turn)), for each card a player draws in a draw step of theirs, the nth of the turn
(defrule this-turn-drew-in-step
   (declare (salience 100))
   (happened (id ?event) (action draw-card) (player ?p))
   (turn (step draw) (active ?p) (nth ?nth))
   =>
   (assert (note (name drew-in-step) (data ?p ?nth ?event) (duration turn))))

; "They can't gain life this turn", from (note (name no-life-gain) (data ?player))
(defrule no-life-gain
   (note (name no-life-gain) (data ?p))
   ?line <- (todo (action gain-life) (player ?p))
   =>
   (retract ?line))

; Whether this spell or permanent has a card type of a card that ?self exiled
(deffunction shares-type-with-exiled (?object ?self)
   (bind ?exiled (exiled-with ?self))
   (any-factp ((?f permanent stack-item) (?z zone-card))
      (and (eq ?f:id ?object) (member$ ?z:id ?exiled) (any-of ?f:types ?z:types))))

; --- The monarch. Its abilities have no source, and belong to whoever was the monarch as they triggered (rule 724.2). ---

(defrule monarch-draws
   (happened (id ?event) (action begin-step) (step end) (player ?c))
   (player (id ?c) (monarch TRUE))
   =>
   (assert (trigger-pending (ability monarch-draws) (controller ?c) (event ?event))))

(defrule monarch-draws-resolve
   (resolving (ability monarch-draws) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule monarch-falls
   (happened (id ?event) (action damage) (combat TRUE) (player ?c) (source ?attacker))
   (player (id ?c) (monarch TRUE))
   (permanent (id ?attacker) (controller ?by) (types $? Creature $?))
   =>
   (assert (trigger-pending (ability monarch-falls) (controller ?c) (event ?event) (about ?by))))

(defrule monarch-falls-resolve
   (resolving (ability monarch-falls) (about ?by))
   =>
   (assert (todo (action become-monarch) (player ?by))))

; --- What stays true of something ---

; (note (name become) (data ?permanent monstrous)), or renowned, for as long as it is on the battlefield
(defrule become
   (happened (action become) (object ?p) (tag ?what))
   =>
   (assert (note (name become) (data ?p ?what))))

; --- Counters with a rule of their own ---

; If a permanent with a stun counter would become untapped, remove one from it instead (rule 122.1d).
(defrule stun-counter
   ?line <- (todo (action untap) (object ?p))
   (permanent (id ?p) (tapped TRUE) (counters $?counters&:(> (counter-count stun ?counters) 0)))
   =>
   (retract ?line)
   (assert (todo (action add-counters) (object ?p) (counters stun -1))))

; If a permanent with a finality counter would be put into a graveyard, exile it instead (rule 122.1h).
(defrule finality-counter
   (todo (id ?line) (action move) (object ?p) (to graveyard))
   (permanent (id ?p) (left FALSE) (counters $?counters&:(> (counter-count finality ?counters) 0)))
   =>
   (assert (proposal (line ?line) (rule finality) (changes to exile))))

; "If that creature would die this turn, exile it instead", from (note (name exile-if-dies) (data ?p) (duration turn))
(defrule exile-if-dies
   (note (name exile-if-dies) (data ?p))
   (todo (id ?line) (action move) (object ?p) (to graveyard))
   =>
   (assert (proposal (line ?line) (rule exile-if-dies) (changes to exile))))

; "That creature enters with an additional +1/+1 counter on it", said of a spell, from
; (note (name enters-with-more) (source ?source) (data ?spell ?kind ?many) (duration turn))
(defrule enters-with-more
   (note (name enters-with-more) (source ?source) (data ?spell ?kind ?many&:(> ?many 0)))
   (todo (id ?line) (action move) (object ?spell) (to battlefield))
   =>
   (assert (proposal (line ?line) (rule enters-with-more) (source ?source) (counters ?kind ?many))))

; "That spell gains haste until end of turn", for a permanent spell, from (note (name enters-gaining) (data ?spell $?keywords) (duration turn))
(defrule enters-gaining
   (note (name enters-gaining) (data ?spell $?keywords))
   (happened (action enter-battlefield) (was ?spell) (object ?e))
   (permanent (id ?e) (timestamp ?t))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?e) (operations layer 6 add-keywords ?keywords))))

; "If it would leave the battlefield, exile it instead of putting it anywhere else", from (note (name exile-if-leaves) (data ?p))
(defrule exile-if-leaves
   (note (name exile-if-leaves) (data ?p))
   (todo (id ?line) (action move) (object ?p) (to ~exile&~battlefield))
   =>
   (assert (proposal (line ?line) (rule exile-if-leaves) (changes to exile))))

; "This doesn't untap during your untap step", from (stays-tapped-itself (card ?card))
(deftemplate stays-tapped-itself (slot card))

(defrule stays-tapped-itself
   (turn (step untap) (active ?c))
   (stays-tapped-itself (card ?card))
   (permanent (id ?p) (card ?card) (controller ?c))
   ?line <- (todo (action untap) (object ?p))
   =>
   (retract ?line))

; --- "At the beginning of the next end step" ---
; (note (name later) (source ?self) (player ?c) (data ?ability ?step ?whose ?about)). whose is any, the player whose
; step it must be, or the tag of a phase that an effect added, and about is what the ability remembers. An amount may follow,
; which it remembers as well. The step main is either main phase.
(defrule later
   ?note <- (note (name later) (source ?source) (player ?c) (data ?ability ?step ?whose ?about $?much) (timestamp ?made))
   (happened (id ?event) (action begin-step) (step ?now) (player ?p) (tag ?tag))
   (test (or (eq ?now ?step) (and (eq ?step main) (member$ ?now (create$ main-1 main-2)))))
   (test (or (eq ?whose any) (eq ?whose ?p) (eq ?whose ?tag)))
   =>
   (retract ?note)
   (assert (trigger-pending (ability ?ability) (source ?source) (controller ?c) (event ?event) (about ?about)
                            (much (if (> (length$ ?much) 0) then (nth$ 1 ?much) else nil)) (which ?made) (single TRUE))))
