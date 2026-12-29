; oracle 9057053fb56b
; Faerie Mastermind
; Flash
; Flying
; Whenever an opponent draws their second card each turn, you draw a card.
; {3}{U}: Each player draws a card.

; The engine handles flash. Flying will matter once there is combat.
(defrule faerie-mastermind-1-trigger
   (happened (id ?event) (action draw-card) (player ?opponent) (nth 2))
   (permanent (id ?p) (card faerie-mastermind) (controller ?c&~?opponent) (left FALSE))
   =>
   (assert (trigger-pending (ability faerie-mastermind-1) (source ?p) (controller ?c) (event ?event))))

(defrule faerie-mastermind-1-resolve
   (resolving (ability faerie-mastermind-1) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule faerie-mastermind-2
   (choosing (player ?c))
   (permanent (id ?p) (card faerie-mastermind) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card faerie-mastermind)
                   (ability faerie-mastermind-2) (cost 3 U))))

(defrule faerie-mastermind-2-resolve
   (resolving (ability faerie-mastermind-2))
   (player (id ?anyone))
   =>
   (assert (todo (action draw) (player ?anyone) (count 1))))
