.equ latura, 35
.bss
n:          .space 4
k:          .space 4
tabel:      .space latura * latura * 4
.section .rodata
citire:     .asciz "%ld %ld"
afisare:    .asciz "%lu\n"
eroare:     .asciz "Se cere 0 <= k <= n <= 34."

.text
.globl C, main

C:
    pushl %ebp
    movl  %esp, %ebp
    pushl %ebx
    pushl %edi

    movl  8(%ebp), %ecx
    movl  12(%ebp), %edx
    movl  $1, %eax
    testl %edx, %edx
    jz    gata
    cmpl  %ecx, %edx
    je    gata

    imull $latura, %ecx, %edi
    addl  %edx, %edi
    movl  tabel(,%edi,4), %eax
    testl %eax, %eax
    jnz   gata

    decl  %ecx
    subl  $8, %esp
    pushl %edx
    pushl %ecx
    call  C
    movl  %eax, %ebx

    decl  4(%esp)
    call  C
    addl  $16, %esp
    addl  %ebx, %eax
    movl  %eax, tabel(,%edi,4)
gata:
    popl  %edi
    popl  %ebx
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp
    subl  $12, %esp
    pushl $k
    pushl $n
    pushl $citire
    call  scanf
    addl  $24, %esp
    cmpl  $2, %eax
    jne   invalid
    movl  n, %eax
    cmpl  $34, %eax
    ja    invalid
    cmpl  %eax, k
    ja    invalid

    pushl k
    pushl n
    call  C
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
