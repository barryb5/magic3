; Role tokens (rule 111.10), each an Aura with enchant creature. An effect creates one already attached to a creature, with a
; create-token line that names a host. The engine sees to it that each player keeps only their newest on each permanent.

(deffacts roles
   (enchant (card cursed) (types Creature))
   (enchant (card monster) (types Creature))
   (enchant (card royal) (types Creature))
   (enchant (card sorcerer) (types Creature))
   (enchant (card virtuous) (types Creature))
   (enchant (card wicked) (types Creature))
   (enchant (card young-hero) (types Creature))
   (attached-gets (card cursed) (operations layer 7b power 1 toughness 1))
   (attached-gets (card monster) (operations layer 6 add-keywords trample layer 7c power 1 toughness 1))
   (attached-gets (card royal) (operations layer 6 add-keywords ward-1 layer 7c power 1 toughness 1))
   (attached-gets (card sorcerer) (operations layer 7c power 1 toughness 1))
   (attached-gets (card wicked) (operations layer 7c power 1 toughness 1)))

; Virtuous: +1/+1 for each enchantment you control.
(defrule virtuous-role
   (logical (permanent (id ?role) (prints virtuous) (controller ?c) (timestamp ?t) (attached-to ~nil) (left FALSE))
            (permanent (id ?each) (controller ?c) (types $? Enchantment $?) (left FALSE)))
   =>
   (assert (effect (source ?role) (timestamp ?t) (duration source) (printed TRUE) (affects attached source) (each ?each)
                   (operations layer 7c power 1 toughness 1))))

; Sorcerer and Young Hero give the creature an ability, so it belongs to whoever controls the creature. The Role is what the
; ability is about, so that two of them trigger separately.
(defrule sorcerer-role-trigger
   (happened (id ?event) (action attack) (object ?p))
   (permanent (id ?role) (card sorcerer) (attached-to ?p) (left FALSE))
   (permanent (id ?p) (controller ?c))
   =>
   (assert (trigger-pending (ability sorcerer-role) (source ?p) (controller ?c) (event ?event) (about ?role))))

(defrule sorcerer-role-resolve
   (resolving (ability sorcerer-role) (controller ?c))
   =>
   (assert (todo (action scry) (player ?c) (count 1))))

(defrule young-hero-role-trigger
   (happened (id ?event) (action attack) (object ?p))
   (permanent (id ?role) (card young-hero) (attached-to ?p) (left FALSE))
   (permanent (id ?p) (controller ?c) (toughness ?toughness&:(<= ?toughness 3)))
   =>
   (assert (trigger-pending (ability young-hero-role) (source ?p) (controller ?c) (event ?event) (about ?role))))

(defrule young-hero-role-resolve
   (resolving (ability young-hero-role) (source ?p))
   (permanent (id ?p) (toughness ?toughness&:(<= ?toughness 3)) (left FALSE))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 1))))

; Wicked: when this is put into a graveyard from the battlefield, each opponent loses 1 life.
(defrule wicked-role-trigger
   (happened (id ?event) (from battlefield) (to graveyard) (was ?role))
   (permanent (id ?role) (card wicked) (controller ?c))
   =>
   (assert (trigger-pending (ability wicked-role) (source ?role) (controller ?c) (event ?event))))

(defrule wicked-role-resolve
   (resolving (ability wicked-role) (controller ?c))
   (player (id ?o&~?c))
   =>
   (assert (todo (action lose-life) (player ?o) (amount 1))))
