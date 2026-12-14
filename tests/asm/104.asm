.bss
n:          .space 4
termeni:    .space 48 * 4
.section .rodata
citire:     .asciz "%ld"
afisare:    .asciz "Al %ld-lea termen din sirul lui Fibonacci este %lu.\n"
eroare:     .asciz "Se cere 0 <= n <= 47."

.text
.globl fibonacci, main

fibonacci:
    pushl %ebp
    movl  %esp, %ebp
    pushl %ebx
    pushl %esi

    movl  8(%ebp), %ebx
    movl  %ebx, %eax
    cmpl  $1, %ebx
    jbe   gata
    movl  termeni(,%ebx,4), %eax
    testl %eax, %eax
    jnz   gata

    leal  -1(%ebx), %eax
    subl  $12, %esp
    pushl %eax
    call  fibonacci
    movl  %eax, %esi

    decl  (%esp)
    call  fibonacci
    addl  $16, %esp
    addl  %esi, %eax
    movl  %eax, termeni(,%ebx,4)
gata:
    popl  %esi
    popl  %ebx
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
    cmpl  $47, n
    ja    invalid

    subl  $4, %esp
    pushl n
    call  fibonacci

    subl  $4, %esp
    pushl %eax
    pushl n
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
