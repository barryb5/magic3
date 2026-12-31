; oracle 754b5d5a622c
; Flickering Ward
; Enchant creature
; As this Aura enters, choose a color.
; Enchanted creature has protection from the chosen color. This effect doesn't remove this Aura.
; {W}: Return this Aura to its owner's hand.

(deffacts flickering-ward
   (enchant (card flickering-ward) (types Creature))
   (enters-choosing (card flickering-ward) (what color)))

; "This effect doesn't remove this Aura", so the keyword names it as an exception.
(defrule flickering-ward-protection
   (logical (permanent (id ?p) (prints flickering-ward) (timestamp ?t) (attached-to ~nil) (chosen-color ?color&~nil)
                       (left FALSE)))
   =>
   (assert (effect (source ?p) (timestamp ?t) (duration source) (printed TRUE) (affects attached source)
                   (operations layer 6 add-keywords (sym-cat protection-from- ?color -except- ?p)))))

(defrule flickering-ward-1
   (choosing (player ?c))
   (permanent (id ?p) (card flickering-ward) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card flickering-ward) (ability flickering-ward-1)
                   (cost W))))

(defrule flickering-ward-1-resolve
   (resolving (ability flickering-ward-1) (source ?p))
   =>
   (assert (todo (action move) (object ?p) (to hand))))
