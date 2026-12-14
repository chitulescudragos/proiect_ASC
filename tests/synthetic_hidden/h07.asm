.data
a_val:  .long 12345
b_val:  .long -67
u_val:  .long 1000
d_val:  .long 37

.bss
res_lo: .space 4
res_hi: .space 4

.text
.globl main
main:
    movl a_val, %eax
    imull b_val
    movl %eax, res_lo
    movl %edx, res_hi

    movl a_val, %ecx
    imull b_val, %ecx
    imull $12, %ecx, %edx
    imull $-128, a_val, %esi
    imull $1000, %ecx, %edi
    imull $2048, a_val, %ebx

    movl u_val, %eax
    mull d_val

    movl u_val, %eax
    xorl %edx, %edx
    divl d_val

    movl $-12345, %eax
    cltd
    idivl d_val

    movw $-45, %ax
    cbtw
    cwtl
    cltd

    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
