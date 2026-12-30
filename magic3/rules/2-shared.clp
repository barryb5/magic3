; Rules used by more than one card.

(deffunction counter-count (?name ?counters)
   (bind ?at (member$ ?name ?counters))
   (if ?at then (nth$ (+ ?at 1) ?counters) else 0))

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

; Every colour among permanents this player controls
(deffunction colors-of (?player)
   (bind ?found (create$))
   (progn$ (?color (create$ W U B R G))
      (if (any-factp ((?f permanent)) (and (eq ?f:controller ?player) (eq ?f:left FALSE) (member$ ?color ?f:colors)))
         then (bind ?found (create$ ?found ?color))))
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

(deffunction is-creature (?id)
   (any-factp ((?f permanent)) (and (eq ?f:id ?id) (member$ Creature ?f:types))))

(deffunction is-planeswalker-of (?id ?player)
   (any-factp ((?f permanent)) (and (eq ?f:id ?id) (eq ?f:controller ?player) (member$ Planeswalker ?f:types))))

(deffunction propose-tapped (?line)
   (assert (proposal (line ?line) (rule enters-tapped) (changes tapped TRUE))))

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

; Extra land plays, and no maximum hand size
(defrule grants
   (choosing (player ?c))
   (permanent (id ?p) (card ?card) (controller ?c))
   (grants (card ?card) (what ?what) (amount ?n))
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

(defrule copy-command-tower
   (copies-land (copier ?p) (land ?land))
   (permanent (id ?p) (card ?card) (controller ?c) (counters $?counters))
   (permanent (id ?land) (card command-tower) (controller ?o))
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
   (player (id ?p) (poison ?n&:(> ?n 0)))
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
   =>
   (assert (todo (action add-poison) (player ?p) (amount 1))))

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
; follows ends this, whether or not it was tapped.
(defrule stays-tapped
   (note (name stays-tapped) (data ?p))
   (turn (step untap) (active ?c))
   (permanent (id ?p) (controller ?c))
   ?line <- (todo (action untap) (object ?p))
   =>
   (retract ?line))

(defrule stays-tapped-ends
   (happened (action begin-step) (step upkeep) (player ?c))
   (permanent (id ?p) (controller ?c))
   ?note <- (note (name stays-tapped) (data ?p))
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

(defrule this-turn-combat-damage
   (happened (action damage) (combat TRUE) (player ?p&~nil))
   =>
   (this-turn combat-damage ?p))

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
; (note (name later) (source ?self) (player ?c) (data ?ability ?step ?whose ?about)). whose is any, or the player whose
; step it must be, and about is what the ability remembers.
(defrule later
   ?note <- (note (name later) (source ?source) (player ?c) (data ?ability ?step ?whose ?about))
   (happened (id ?event) (action begin-step) (step ?step) (player ?p))
   (test (or (eq ?whose any) (eq ?whose ?p)))
   =>
   (retract ?note)
   (assert (trigger-pending (ability ?ability) (source ?source) (controller ?c) (event ?event) (about ?about))))
