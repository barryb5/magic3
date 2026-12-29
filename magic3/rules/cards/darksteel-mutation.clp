; oracle 5ff2b4e9552b
; Darksteel Mutation
; Enchant creature
; Enchanted creature is an Insect artifact creature with base power and toughness 0/1 and has indestructible, and it loses all other abilities, card types, and creature types.

(deffacts darksteel-mutation
   (enchant (card darksteel-mutation) (types Creature))
   (attached-gets (card darksteel-mutation)
                  (operations layer 4 set-types Artifact Creature set-subtypes Insect
                              layer 6 lose-all TRUE add-keywords indestructible
                              layer 7b power 0 toughness 1)))
