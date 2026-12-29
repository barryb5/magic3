; oracle 30ad3bf5a97d
; Razorgrass Field
; As this land enters, you may pay 3 life. If you don't, it enters tapped.
; {T}: Add {W}.

(deffacts razorgrass-field
   (enters-tapped-unless (card razorgrass-field) (life 3))
   (taps-for (card razorgrass-field) (mana W)))
