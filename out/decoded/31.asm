.data
s:
    .asciz "ABC 123"
lungime = . - s - 1
.bss
t:
    .space lungime + 1
.text
.globl main
main:
    xorl %eax, %eax
    movl $lungime, %ecx
    jecxz afiseaza
copiaza:
    movb s - 1(%ecx), %dl
    movb %dl, t(%eax)
    incl %eax
    loop copiaza
afiseaza:
    movb $0, t(%eax)
    subl $8, %esp
    pushl $t
    call puts
    addl $12, %esp
    xorl %eax, %eax
    ret
