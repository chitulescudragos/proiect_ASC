.bss
        .balign 16
big_buf:    .space 65536
        .balign 16
zero_buf:   .zero 4096
        .balign 8
skip_buf:   .skip 1024
        .balign 4
counter:    .space 4

.text
.globl main
main:
    movl $16, %ecx
    xorl %esi, %esi
fill_big:
    movl %esi, big_buf(,%esi,4)
    movl %esi, zero_buf(,%esi,4)
    movb %cl, skip_buf(%esi)
    incl %esi
    loop fill_big

    movl $15, %edx
    movl big_buf(,%edx,4), %eax
    addl zero_buf(,%edx,4), %eax
    movzbl skip_buf(%edx), %ebx
    addl %ebx, %eax
    movl %eax, counter

    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
