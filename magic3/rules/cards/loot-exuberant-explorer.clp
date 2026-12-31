; oracle c60b9b2867c5
; Loot, Exuberant Explorer
; You may play an additional land on each of your turns.
; {4}{G}{G}, {T}: Look at the top six cards of your library. You may reveal a creature card with mana value less than or equal to the number of lands you control from among them and put it onto the battlefield. Put the rest on the bottom in a random order.

(deffacts loot-exuberant-explorer
   (grants (card loot-exuberant-explorer) (what lands)))

(defrule loot-exuberant-explorer-1
   (choosing (player ?c))
   (permanent (id ?p) (card loot-exuberant-explorer) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card loot-exuberant-explorer)
                   (ability loot-exuberant-explorer-1) (cost 4 G G) (tap TRUE))))

(defrule loot-exuberant-explorer-1-resolve
   (resolving (ability loot-exuberant-explorer-1) (controller ?c))
   =>
   (assert (todo (action dig) (player ?c) (reveals taken) (count 6) (types Creature) (to battlefield) (rest bottom)
                 (amount (length$ (find-all-facts ((?f permanent))
                    (and (eq ?f:controller ?c) (eq ?f:left FALSE) (member$ Land ?f:types))))))))
