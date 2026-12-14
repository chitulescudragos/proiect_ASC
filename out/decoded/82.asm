.data
numar:
    .long 23
x:
    .word 23
y:
    .word 7
nume:
    .asciz "Ana"
format_long:
    .asciz "Numarul de afisat este: %ld\n"
format_int:
    .asciz "Numarul de afisat este: %d\n"
format_suma:
    .asciz "Suma numerelor %hu si %hu este %hu\n"
format_nume:
    .asciz "Numele studentului cu cea mai mare medie este %s\n"
.text
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    pushl numar
    pushl $format_long
    call printf
    addl $8, %esp
    pushl numar
    pushl $format_int
    call printf
    addl $8, %esp
    movzwl x, %eax
    movzwl y, %ecx
    leal (%eax, %ecx), %edx
    subl $8, %esp
    pushl %edx
    pushl %ecx
    pushl %eax
    pushl $format_suma
    call printf
    addl $24, %esp
    pushl $nume
    pushl $format_nume
    call printf
    xorl %eax, %eax
    leave
    ret
