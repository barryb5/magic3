; oracle afd657efff9f
; Prismatic Undercurrents
; Vivid — When this enchantment enters, search your library for up to X basic land cards, where X is the number of colors among permanents you control. Reveal those cards, put them into your hand, then shuffle.
; You may play an additional land on each of your turns.

(deffacts prismatic-undercurrents
   (grants (card prismatic-undercurrents) (what lands)))

(defrule prismatic-undercurrents-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (card prismatic-undercurrents) (controller ?c))
   =>
   (assert (trigger-pending (ability prismatic-undercurrents-1) (source ?p) (controller ?c) (event ?event))))

(defrule prismatic-undercurrents-1-resolve
   (resolving (ability prismatic-undercurrents-1) (controller ?c))
   =>
   (bind ?x 0)
   (progn$ (?color (create$ W U B R G))
      (if (any-factp ((?f permanent)) (and (eq ?f:controller ?c) (eq ?f:left FALSE) (member$ ?color ?f:colors)))
         then (bind ?x (+ ?x 1))))
   (assert (todo (action search) (player ?c) (reveals taken) (count ?x) (types Land) (supertypes Basic) (to hand))))
