; oracle 59ee137ca76f
; Approach of the Second Sun
; If this spell was cast from your hand and you've cast another spell named Approach of the Second Sun this game, you win the game. Otherwise, put Approach of the Second Sun into its owner's library seventh from the top and you gain 7 life.

; Remembers every one cast this game, from anywhere and even if it was countered.
(defrule approach-of-the-second-sun-cast
   (happened (action cast) (card approach-of-the-second-sun) (player ?c) (object ?spell))
   =>
   (assert (note (name approach-cast) (data ?c ?spell))))

(defrule approach-of-the-second-sun
   (resolving (ability spell) (card approach-of-the-second-sun) (controller ?c) (object ?spell) (from ?from))
   =>
   (if (and (eq ?from hand)
            (any-factp ((?f note)) (and (eq ?f:name approach-cast) (eq (nth$ 1 ?f:data) ?c) (neq (nth$ 2 ?f:data) ?spell))))
      then (assert (todo (action win-game) (player ?c)))
      else (assert (todo (action move) (object ?spell) (to library) (position 7)))
           (assert (todo (action gain-life) (player ?c) (amount 7)))))
