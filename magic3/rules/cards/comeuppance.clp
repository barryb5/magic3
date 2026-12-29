; oracle 8ab7b3ec8821
; Comeuppance
; Prevent all damage that would be dealt to you and planeswalkers you control this turn by sources you don't control. If damage from a creature source is prevented this way, Comeuppance deals that much damage to that creature. If damage from a noncreature source is prevented this way, Comeuppance deals that much damage to the source's controller.

(defrule comeuppance
   (resolving (ability spell) (card comeuppance) (controller ?c) (object ?spell))
   =>
   (assert (note (name comeuppance) (data ?c ?spell) (duration turn))))

; It goes before other prevention, so that the damage comes back. Damage it deals is never sent back again, or two of
; these could go on forever.
(defrule comeuppance-prevents
   (declare (salience 10))
   (note (name comeuppance) (data ?c ?spell))
   ?line <- (todo (action damage) (player ?to) (object ?p) (source ?source) (amount ?n) (reason ?reason))
   (test (and (or (eq ?to ?c) (is-planeswalker-of ?p ?c)) (neq (controller-of ?source) ?c)))
   =>
   (retract ?line)
   (bind ?their (controller-of ?source))
   (if (and (neq ?reason comeuppance) (neq ?their nil)) then
      (if (is-creature ?source)
         then (assert (todo (action damage) (source ?spell) (object ?source) (amount ?n) (reason comeuppance) (colors W)))
         else (assert (todo (action damage) (source ?spell) (player ?their) (amount ?n) (reason comeuppance) (colors W))))))
