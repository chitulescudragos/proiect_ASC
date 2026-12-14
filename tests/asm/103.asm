.bss
n:          .space 4
.section .rodata
citire:     .asciz "%ld"
afisare:    .asciz "%lu\n"
eroare:     .asciz "Se cere 0 <= n <= 12."

.text
.globl factorial, main

factorial:
    pushl %ebp
    movl  %esp, %ebp
    movl  8(%ebp), %eax
    testl %eax, %eax
    jz    zero_factorial

    decl  %eax
    subl  $4, %esp
    pushl %eax
    call  factorial
    imull 8(%ebp), %eax
    leave
    ret

zero_factorial:
    movl  $1, %eax
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp
    pushl $n
    pushl $citire
    call  scanf
    addl  $8, %esp
    cmpl  $1, %eax
    jne   invalid
    cmpl  $12, n
    ja    invalid

    subl  $4, %esp
    pushl n
    call  factorial
    addl  $8, %esp
    pushl %eax
    pushl $afisare
    call  printf
    xorl  %eax, %eax
    leave
    ret
invalid:
    subl  $4, %esp
    pushl $eroare
    call  puts
    movl  $1, %eax
    leave
    ret
