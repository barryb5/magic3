; oracle 07c2c4b906d6
; Riot Control
; You gain 1 life for each creature your opponents control. Prevent all damage that would be dealt to you this turn.

(defrule riot-control
   (resolving (ability spell) (card riot-control) (controller ?c))
   =>
   (assert (todo (action gain-life) (player ?c) (amount (length$ (find-all-facts ((?f permanent))
      (and (neq ?f:controller ?c) (member$ Creature ?f:types)))))))
   (assert (prevention (to-player ?c) (duration turn))))
