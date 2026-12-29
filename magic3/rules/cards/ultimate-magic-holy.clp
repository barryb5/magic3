; oracle 21631588db32
; Ultimate Magic: Holy
; Permanents you control gain indestructible until end of turn. If this spell was cast from exile, prevent all damage that would be dealt to you this turn.
; Foretell {2}{W} (During your turn, you may pay {2} and exile this card from your hand face down. Cast it on a later turn for its foretell cost.)

(deffacts ultimate-magic-holy
   (foretell (card ultimate-magic-holy) (cost 2 W)))

(defrule ultimate-magic-holy
   (resolving (ability spell) (card ultimate-magic-holy) (controller ?c) (timestamp ?t))
   (permanent (id ?p) (controller ?c))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p) (operations layer 6 add-keywords indestructible))))

(defrule ultimate-magic-holy-from-exile
   (resolving (ability spell) (card ultimate-magic-holy) (controller ?c) (from exile))
   =>
   (assert (prevention (to-player ?c) (duration turn))))
