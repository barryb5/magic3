; oracle 0f1fadf83ad5
; Mission Briefing
; Surveil 2, then choose an instant or sorcery card in your graveyard. You may cast it this turn. If that spell would be put into your graveyard, exile it instead. (To surveil 2, look at the top two cards of your library, then put any number of them into your graveyard and the rest on top of your library in any order.)

(defrule mission-briefing
   (resolving (ability spell) (card mission-briefing) (controller ?c))
   =>
   (assert (todo (action surveil) (player ?c) (count 2)))
   (assert (todo (action choose) (player ?c) (count 1) (least 1) (ability mission-briefing-permit)
                 (reason "Choose an instant or sorcery card in your graveyard."))))

(defrule mission-briefing-choices
   (picking (id ?id) (ability mission-briefing-permit) (controller ?c))
   (zone-card (id ?card) (zone graveyard) (owner ?c) (types $? Instant|Sorcery $?))
   =>
   (assert (may-pick (for ?id) (object ?card))))

(defrule mission-briefing-permit
   (resolving (ability mission-briefing-permit) (controller ?c))
   (chosen (object ?card))
   =>
   (assert (permit (player ?c) (object ?card) (duration turn) (exile TRUE))))
