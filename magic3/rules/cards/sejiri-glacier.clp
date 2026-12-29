; oracle 62eaabf87bf8
; Sejiri Glacier
; This land enters tapped.
; {T}: Add {W}.

(deffacts sejiri-glacier
   (enters-tapped (card sejiri-glacier))
   (taps-for (card sejiri-glacier) (mana W)))
