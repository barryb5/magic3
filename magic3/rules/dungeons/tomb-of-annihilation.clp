; Tomb of Annihilation

(deffacts tomb-of-annihilation
   (dungeon (name "Tomb of Annihilation") (key tomb-of-annihilation))
   (room (card tomb-of-annihilation) (number 1) (name "Trapped Entry") (leads 2 4) (does trapped-entry))
   (room (card tomb-of-annihilation) (number 2) (name "Veils of Fear") (leads 3) (does veils-of-fear))
   (room (card tomb-of-annihilation) (number 3) (name "Sandfall Cell") (leads 5) (does sandfall-cell))
   (room (card tomb-of-annihilation) (number 4) (name "Oubliette") (leads 5) (does oubliette))
   (room (card tomb-of-annihilation) (number 5) (name "Cradle of the Death God") (does cradle-of-the-death-god))
   (object-cost (ability veils-of-fear-price) (does discard) (from hand))
   (object-cost (ability sandfall-cell-price) (does sacrifice)))

; Each player loses 1 life.
(defrule trapped-entry
   (resolving (ability trapped-entry))
   (player (id ?p))
   =>
   (assert (todo (action lose-life) (player ?p) (amount 1))))

; Each player loses 2 life unless they discard a card.
(defrule veils-of-fear
   (resolving (ability veils-of-fear))
   (player (id ?p))
   =>
   (assert (todo (action offer) (player ?p) (pay-with veils-of-fear-price) (otherwise tomb-lose-2)
                 (reason "Discard a card, or lose 2 life?"))))

; Each player loses 2 life unless they sacrifice a creature, artifact, or land of their choice.
(defrule sandfall-cell
   (resolving (ability sandfall-cell))
   (player (id ?p))
   =>
   (assert (todo (action offer) (player ?p) (pay-with sandfall-cell-price) (otherwise tomb-lose-2)
                 (reason "Sacrifice a creature, artifact, or land, or lose 2 life?"))))

(defrule sandfall-cell-choices
   (picking (id ?id) (ability sandfall-cell-price) (controller ?c))
   (permanent (id ?p) (controller ?c) (types $? Creature|Artifact|Land $?) (left FALSE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule tomb-lose-2
   (resolving (ability tomb-lose-2) (asked ?p))
   =>
   (assert (todo (action lose-life) (player ?p) (amount 2))))

; Discard a card and sacrifice a creature, an artifact, and a land. Each step picks one and leads to the next.
(deftemplate oubliette-step (slot step) (slot type) (slot next))

(deffacts oubliette-steps
   (oubliette-step (step oubliette) (type Creature) (next oubliette-2))
   (oubliette-step (step oubliette-2) (type Artifact) (next oubliette-3))
   (oubliette-step (step oubliette-3) (type Land) (next oubliette-4)))

(defrule oubliette-discard
   (declare (salience 1))
   (resolving (ability oubliette) (controller ?c))
   =>
   (assert (todo (action discard) (player ?c) (count 1))))

(defrule oubliette-choose
   (resolving (ability ?step) (controller ?c))
   (oubliette-step (step ?step) (type ?type) (next ?next))
   =>
   (assert (todo (action choose) (player ?c) (count 1) (least 1) (ability ?next) (reason (str-cat "Sacrifice: " ?type "."))))) 

(defrule oubliette-choices
   (picking (id ?id) (ability ?next) (controller ?c))
   (oubliette-step (type ?type) (next ?next))
   (permanent (id ?p) (controller ?c) (types $? ?type $?) (left FALSE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule oubliette-sacrifice
   (declare (salience 1))
   (resolving (ability oubliette-2|oubliette-3|oubliette-4))
   (chosen (object ?p))
   =>
   (assert (todo (action sacrifice) (object ?p))))

; Create The Atropal, a legendary 4/4 black God Horror creature token with deathtouch.
(defrule cradle-of-the-death-god
   (resolving (ability cradle-of-the-death-god) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (name "The Atropal") (supertypes Legendary) (types Creature)
                 (subtypes God Horror) (colors B) (keywords deathtouch) (power 4) (toughness 4))))
