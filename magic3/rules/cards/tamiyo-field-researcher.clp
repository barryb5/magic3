; oracle 2b6ba97ce9d6
; Tamiyo, Field Researcher
; +1: Choose up to two target creatures. Until your next turn, whenever either of those creatures deals combat damage, you draw a card.
; −2: Tap up to two target nonland permanents. They don't untap during their controller's next untap step.
; −7: Draw three cards. You get an emblem with "You may cast spells from your hand without paying their mana costs."

(deffacts tamiyo-field-researcher
   (loyalty-ability (card tamiyo-field-researcher) (does tamiyo-1) (loyalty 1))
   (loyalty-ability (card tamiyo-field-researcher) (does tamiyo-2) (loyalty -2))
   (loyalty-ability (card tamiyo-field-researcher) (does tamiyo-3) (loyalty -7))
   (needs-target (ability tamiyo-1) (min 0) (max 2))
   (needs-target (ability tamiyo-2) (min 0) (max 2)))

(defrule tamiyo-1-targets
   (picking (id ?id) (ability tamiyo-1))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

; The timestamp keeps two uses on one creature apart, because each draws a card.
(defrule tamiyo-1-resolve
   (resolving (ability tamiyo-1) (controller ?c) (source ?source) (timestamp ?t))
   (target (object ?p))
   =>
   (assert (note (name tamiyo) (source ?source) (data ?p ?c ?t) (duration next-turn) (player ?c))))

; Damage one creature deals to several things at once is one event, so only the first line of it counts.
(defrule tamiyo-1-trigger
   (happened (id ?event) (action damage) (combat TRUE) (source ?p))
   (not (happened (id ?earlier&:(< ?earlier ?event)) (action damage) (combat TRUE) (source ?p)))
   (note (name tamiyo) (source ?source) (data ?p ?c ?t))
   =>
   (assert (trigger-pending (ability tamiyo-draw) (source ?source) (controller ?c) (event ?event) (about ?t))))

(defrule tamiyo-draw
   (resolving (ability tamiyo-draw) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule tamiyo-2-targets
   (picking (id ?id) (ability tamiyo-2))
   (permanent (id ?p) (types $?types&:(not (member$ Land ?types))))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule tamiyo-2-resolve
   (resolving (ability tamiyo-2))
   (target (object ?p))
   =>
   (assert (todo (action tap) (object ?p)))
   (assert (note (name stays-tapped) (data ?p))))

; The emblem is a note that never ends.
(defrule tamiyo-3-resolve
   (resolving (ability tamiyo-3) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 3)))
   (assert (note (name tamiyo-emblem) (data ?c))))

(defrule tamiyo-emblem
   (choosing (player ?c))
   (note (name tamiyo-emblem) (data ?c))
   =>
   (assert (allowance (player ?c) (what free-spells))))
