.section .rodata
sursa:      .asciz "Salut, ASC!"
.equ lungime, . - sursa
.bss
destinatie: .space lungime

.text
.globl main, memcpy
.hidden memcpy

memcpy:
    pushl %ebp
    movl  %esp, %ebp
    pushl %esi
    pushl %edi

    movl  8(%ebp), %edi
    movl  12(%ebp), %esi
    movl  16(%ebp), %ecx
    movl  %edi, %eax
    cld
    rep movsb

    popl  %edi
    popl  %esi
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp
    subl  $12, %esp
    pushl $lungime
    pushl $sursa
    pushl $destinatie
    call  memcpy

    movl  %eax, (%esp)
    call  puts
    xorl  %eax, %eax
    leave
    ret
