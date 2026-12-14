.bss
s:      .space 4
s1:     .space 4
.section .rodata
format: .asciz "s = %ld, s1 = %ld\n"

.text
.globl aduna, main

aduna:
    pushl %ebp
    movl  %esp, %ebp
    movl  8(%ebp), %edx
    movl  $0, (%edx)
    xorl  %ecx, %ecx
termen:
    cmpl  12(%ebp), %ecx
    jge   gata
    movl  16(%ebp,%ecx,4), %eax
    addl  %eax, (%edx)
    incl  %ecx
    jmp   termen
gata:
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp

    subl  $4, %esp
    pushl $3
    pushl $2
    pushl $1
    pushl $3
    pushl $s
    call  aduna
    addl  $20, %esp

    subl  $4, %esp
    pushl $20
    pushl $10
    pushl $2
    pushl $s1
    call  aduna
    addl  $16, %esp

    subl  $4, %esp
    pushl s1
    pushl s
    pushl $format
    call  printf
    xorl  %eax, %eax
    leave
    ret
