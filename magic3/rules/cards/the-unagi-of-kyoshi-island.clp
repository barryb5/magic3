; oracle 6912e35d1637
; The Unagi of Kyoshi Island
; Flash
; Ward—Waterbend {4}. (Whenever this creature becomes the target of a spell or ability an opponent controls, counter it unless that player pays {4}. They can tap their artifacts and creatures to help. Each one pays for {1}.)
; Whenever an opponent draws their second card each turn, you draw two cards.

; The engine handles flash.
(defrule unagi-ward-trigger
   (happened (id ?event) (action become-target) (object ?p) (source ?item) (by ?o))
   (permanent (id ?p) (card the-unagi-of-kyoshi-island) (controller ?c&~?o))
   =>
   (assert (trigger-pending (ability unagi-ward) (source ?p) (controller ?c) (event ?event) (about ?item))))

(defrule unagi-ward-resolve
   (resolving (ability unagi-ward) (about ?item))
   (stack-item (id ?item) (controller ?o))
   =>
   (assert (todo (action offer) (player ?o) (cost 4) (waterbend TRUE) (otherwise ward-counter)
                 (reason "Ward: pay {4} with mana, or by tapping artifacts and creatures."))))

(defrule unagi-1-trigger
   (happened (id ?event) (action draw-card) (player ?opponent) (nth 2))
   (permanent (id ?p) (card the-unagi-of-kyoshi-island) (controller ?c&~?opponent) (left FALSE))
   =>
   (assert (trigger-pending (ability unagi-1) (source ?p) (controller ?c) (event ?event))))

(defrule unagi-1-resolve
   (resolving (ability unagi-1) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 2))))
