; oracle 6044d025065d
; Shigeki, Jukai Visionary
; {1}{G}, {T}, Return Shigeki to its owner's hand: Reveal the top four cards of your library. You may put a land card from among them onto the battlefield tapped. Put the rest into your graveyard.
; Channel — {X}{X}{G}{G}, Discard this card: Return X target nonlegendary cards from your graveyard to your hand.

(deffacts shigeki-jukai-visionary
   (hand-ability (card shigeki-jukai-visionary) (does shigeki-jukai-visionary-channel) (cost X X G G))
   (needs-target (ability shigeki-jukai-visionary-channel) (min X) (max X)))

(defrule shigeki-jukai-visionary-1
   (choosing (player ?c))
   (permanent (id ?p) (card shigeki-jukai-visionary) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card shigeki-jukai-visionary)
                   (ability shigeki-jukai-visionary-1) (cost 1 G) (tap TRUE) (to-hand TRUE))))

(defrule shigeki-jukai-visionary-1-resolve
   (resolving (ability shigeki-jukai-visionary-1) (controller ?c))
   =>
   (assert (todo (action dig) (player ?c) (count 4) (types Land) (to battlefield) (tapped TRUE) (rest graveyard))))

(defrule shigeki-jukai-visionary-channel-targets
   (picking (id ?id) (ability shigeki-jukai-visionary-channel) (controller ?c))
   (zone-card (id ?card) (zone graveyard) (owner ?c) (supertypes $?supertypes&:(not (member$ Legendary ?supertypes))))
   =>
   (assert (may-pick (for ?id) (object ?card))))

(defrule shigeki-jukai-visionary-channel-resolve
   (resolving (ability shigeki-jukai-visionary-channel))
   (target (object ?card))
   =>
   (assert (todo (action move) (object ?card) (to hand))))
