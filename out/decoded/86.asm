.bss
x:
    .space 4
y:
    .space 4
.section .rodata
citire:
    .asciz "%ld %ld"
afisare:
    .asciz "x = %ld, y = %ld\n"
.text
.globl main
main:
    pushl $y
    pushl $x
    pushl $citire
    call scanf
    addl $12, %esp
    cmpl $2, %eax
    jne eroare
    pushl y
    pushl x
    pushl $afisare
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
eroare:
    movl $1, %eax
    ret
