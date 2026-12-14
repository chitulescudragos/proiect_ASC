.data
x:      .long 28
.section .rodata
format: .asciz "perfect(%ld) = %d\n"

.text
.globl perfect, main

perfect:
    pushl %ebp
    movl  %esp, %ebp
    pushl %ebx
    pushl %esi

    xorl  %eax, %eax
    movl  8(%ebp), %esi
    cmpl  $2, %esi
    jl    gata
    shrl  $1, %esi
    xorl  %ebx, %ebx
    movl  $1, %ecx

incearca_divizor:
    movl  8(%ebp), %eax
    xorl  %edx, %edx
    divl  %ecx
    testl %edx, %edx
    jnz   urmatorul
    addl  %ecx, %ebx
    cmpl  8(%ebp), %ebx
    ja    compara
urmatorul:
    incl  %ecx
    cmpl  %esi, %ecx
    jbe   incearca_divizor

compara:
    xorl  %eax, %eax
    cmpl  8(%ebp), %ebx
    sete  %al
gata:
    popl  %esi
    popl  %ebx
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp
    subl  $4, %esp

    pushl x
    call  perfect

    subl  $4, %esp
    pushl %eax
    pushl x
    pushl $format
    call  printf

    xorl  %eax, %eax
    leave
    ret
